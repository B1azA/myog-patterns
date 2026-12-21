"""Tests for extending unequal seam allowances to a miter intersection."""

import numpy as np
import pytest

from myog_patterns import Piece, build_from_spec, piece_to_spec


def unequal_piece(miter: bool) -> Piece:
    return (
        Piece("hem_panel", miter_unequal_allowances=miter)
        .start((0, 0))
        .line_to((100, 0), allowance=40, label="top hem")
        .line_to((100, 60), allowance=10)
        .line_to((0, 60), allowance=10)
        .close(allowance=10)
    )


def _has_vertex(points, target) -> bool:
    return bool(np.any(np.all(np.isclose(points, target, atol=1e-6), axis=1)))


def test_unequal_allowances_default_bevel_and_optional_miter() -> None:
    bevelled = unequal_piece(False).build()
    assert not _has_vertex(bevelled.cut, (-10, -40))
    assert not _has_vertex(bevelled.cut, (110, -40))
    # Top cut segment still spans only the top stitch endpoints (0..100).
    top_pts = bevelled.cut[np.isclose(bevelled.cut[:, 1], -40)]
    assert top_pts[:, 0].min() == pytest.approx(0.0)
    assert top_pts[:, 0].max() == pytest.approx(100.0)
    assert not bevelled.miter_unequal_allowances

    mitred = unequal_piece(True).build()
    assert _has_vertex(mitred.cut, (-10, -40))
    assert _has_vertex(mitred.cut, (110, -40))
    assert _has_vertex(mitred.cut, (110, 70))
    assert _has_vertex(mitred.cut, (-10, 70))
    top_pts = mitred.cut[np.isclose(mitred.cut[:, 1], -40)]
    assert top_pts[:, 0].min() == pytest.approx(-10.0)
    assert top_pts[:, 0].max() == pytest.approx(110.0)
    assert mitred.miter_unequal_allowances


def test_miter_unequal_allowances_respects_miter_limit() -> None:
    piece = (
        Piece("sharp", miter_limit=1.2, miter_unequal_allowances=True)
        .start((0, 0))
        .line_to((100, 0), allowance=40)
        .line_to((100, 60), allowance=10)
        .line_to((0, 60), allowance=10)
        .close(allowance=10)
    )
    # The 90 degree corner extensions fit the limit in this example; a sharper
    # corner with a tiny limit falls back to the bevel step.
    cut = piece.build().cut
    assert _has_vertex(cut, (-10, -40))

    sharp = (
        Piece("sharp", miter_limit=1.01, miter_unequal_allowances=True)
        .start((0, 0))
        .line_to((100, 0), allowance=10)
        .line_to((30, 30), allowance=40)
        .line_to((0, 60), allowance=10)
        .close(allowance=10)
    )
    result = sharp.build()
    assert len(result.cut) >= 3


def test_miter_unequal_allowances_spec_roundtrip_and_transforms() -> None:
    piece = unequal_piece(True)
    spec = piece.to_spec()
    assert spec["settings"]["miter_unequal_allowances"] is True
    rebuilt = build_from_spec(spec)
    result = piece.build()
    assert rebuilt.miter_unequal_allowances is True
    assert np.allclose(rebuilt.cut, result.cut)
    moved = result.translated(5, 5)
    assert moved.miter_unequal_allowances is True
    assert _has_vertex(moved.cut, (-5, -35))
