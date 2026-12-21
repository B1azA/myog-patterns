"""Tests for hem fold lines: geometry, validation, rendering and serialization."""

import numpy as np
import pytest

from myog_patterns import Piece, Sheet, build_from_spec, piece_to_spec, using_units


def rect_with_folds(folds=(10, 10), allowance=None) -> Piece:
    kwargs = {} if allowance is None else {"allowance": allowance}
    return (
        Piece("rect")
        .start((0, 0))
        .line_to((100, 0), folds=folds, **kwargs)
        .line_to((100, 60), folds=folds, **kwargs)
        .line_to((0, 60), folds=folds, **kwargs)
        .close(folds=folds, **kwargs)
    )


def test_double_fold_sets_allowance_and_one_internal_fold_line() -> None:
    result = rect_with_folds((10, 10)).build()
    assert all(edge.allowance == pytest.approx(20.0) for edge in result.edges)
    assert all(edge.folds == (10.0, 10.0) for edge in result.edges)
    assert len(result.fold_lines) == 1
    line = result.fold_lines[0]
    assert line.distance == pytest.approx(10.0)
    assert line.closed and line.edge_letter == "A"
    assert np.allclose(line.points.min(axis=0), [-10.0, -10.0])
    assert np.allclose(line.points.max(axis=0), [110.0, 70.0])
    # Cut line is 20 mm outside the 100 x 60 stitch rectangle.
    assert np.allclose(result.cut.min(axis=0), [-20.0, -20.0])
    assert np.allclose(result.cut.max(axis=0), [120.0, 80.0])


def test_single_fold_has_no_internal_fold_line() -> None:
    result = rect_with_folds((10,)).build()
    assert all(edge.allowance == pytest.approx(10.0) for edge in result.edges)
    assert result.fold_lines == []
    # Single fold line coincides with the base stitch/hem line; label is still noted.
    assert "folds" in result.edges[0].describe()


def test_multiple_unequal_folds_place_lines_at_suffix_sums() -> None:
    result = rect_with_folds((10, 20)).build()
    assert all(edge.allowance == pytest.approx(30.0) for edge in result.edges)
    assert [line.distance for line in result.fold_lines] == [pytest.approx(20.0)]

    result = rect_with_folds((5, 10, 5)).build()
    assert all(edge.allowance == pytest.approx(20.0) for edge in result.edges)
    distances = [line.distance for line in result.fold_lines]
    assert distances == [pytest.approx(15.0), pytest.approx(5.0)]
    assert all(line.closed for line in result.fold_lines)
    low, high = result.fold_lines[0].points.min(axis=0), result.fold_lines[0].points.max(axis=0)
    assert np.allclose(low, [-15.0, -15.0]) and np.allclose(high, [115.0, 75.0])


def test_folds_accept_project_units_and_scalar_width() -> None:
    with using_units("cm"):
        piece = rect_with_folds((1, 1))
        result = piece.build()
    assert all(edge.allowance == pytest.approx(20.0) for edge in result.edges)
    assert result.fold_lines[0].distance == pytest.approx(10.0)

    with using_units("in"):
        piece = Piece("p").start((0, 0)).line_to((10, 0), folds=1).line_to((10, 10)).close()
        result = piece.build()
    assert result.edges[0].allowance == pytest.approx(25.4)
    assert result.fold_lines == []


def test_fold_validation_errors() -> None:
    for bad in (0, -1, True, "wide", [10, -2], [10, 0]):
        with pytest.raises(ValueError, match="fold width"):
            Piece("p").start((0, 0)).line_to((10, 0), folds=bad)
    with pytest.raises(ValueError, match="allowance must equal the sum of fold widths"):
        Piece("p").start((0, 0)).line_to((10, 0), allowance=10, folds=[10, 10])


def test_fold_line_on_single_open_edge() -> None:
    piece = (
        Piece("open")
        .start((0, 0))
        .line_to((100, 0), fold=True)
        .line_to((100, 60), folds=(10, 10))
        .close(allowance=0)
    )
    result = piece.build()
    assert len(result.fold_lines) == 1
    line = result.fold_lines[0]
    assert not line.closed
    assert line.edge_letter == "B"
    assert line.distance == pytest.approx(10.0)
    # Edge B runs upwards at x=100, so the outward offset is +x by 10 mm.
    assert np.allclose(line.points[0], [110.0, 0.0])
    assert np.allclose(line.points[-1], [110.0, 60.0])


def test_fold_line_follows_rounded_corner() -> None:
    piece = (
        Piece("rounded")
        .start((0, 0), corner_radius=10)
        .line_to((100, 0), folds=(10, 10))
        .line_to((100, 60), folds=(10, 10), corner_radius=10)
        .line_to((0, 60), folds=(10, 10), corner_radius=10)
        .close(folds=(10, 10))
    )
    result = piece.build()
    assert len(result.fold_lines) == 1
    line = result.fold_lines[0]
    assert line.closed and line.distance == pytest.approx(10.0)
    # Fold line includes curved points from the rounded corners.
    assert len(line.points) > 4
    assert np.allclose(result.cut.min(axis=0), [-20.0, -20.0], atol=1e-6)
    assert np.allclose(result.cut.max(axis=0), [120.0, 80.0], atol=1e-6)


def test_fold_lines_transform_with_piece_and_mirror_join() -> None:
    result = rect_with_folds((10, 10)).build()
    moved = result.translated(15, -25)
    assert np.allclose(moved.fold_lines[0].points, result.fold_lines[0].points + [15.0, -25.0])
    mirrored = result.mirrored("x", at=0)
    assert np.allclose(mirrored.fold_lines[0].points.min(axis=0), [-110.0, -10.0])
    assert np.allclose(mirrored.fold_lines[0].points.max(axis=0), [10.0, 70.0])

    half = (
        Piece("half")
        .start((0, 0))
        .line_to((60, 0), folds=(10, 10))
        .line_to((60, 80), folds=(10, 10))
        .line_to((0, 80), folds=(10, 10))
    )
    full = half.build().mirror_join("x", at=0)
    assert len(full.fold_lines) == 2
    assert all(len(line.points) >= 2 for line in full.fold_lines)
    assert all(edge.folds == (10.0, 10.0) for edge in full.edges)


def test_spec_roundtrip_includes_folds_and_fold_lines() -> None:
    result = rect_with_folds((10, 10)).build()
    spec = piece_to_spec(rect_with_folds((10, 10)))
    assert spec["connections"][0]["folds"] == [pytest.approx(10.0), pytest.approx(10.0)]
    rebuilt = build_from_spec(spec)
    assert all(edge.folds == (10.0, 10.0) for edge in rebuilt.edges)
    assert len(rebuilt.fold_lines) == len(result.fold_lines)
    assert np.allclose(rebuilt.fold_lines[0].points, result.fold_lines[0].points)


def test_fold_lines_render_in_sheet_tiling_and_dxf(tmp_path) -> None:
    piece = (
        Piece("panel", label="Panel")
        .start((0, 0))
        .line_to((100, 0), folds=(10, 10), fold=False)
        .line_to((100, 60), allowance=10, fold=True)
        .line_to((0, 60), allowance=10)
        .close(allowance=10)
    )
    sheet = Sheet(show_fold_lines=True, show_notches=False, show_darts=False)
    sheet.add(piece)
    svg = sheet.to_svg()
    assert 'class="hem-fold"' in svg and 'class="hem-fold-label"' in svg
    assert ">fold<" in svg
    assert 'class="fold"' in svg  # cut-on-fold edge is still rendered

    hidden = Sheet(show_fold_lines=False, show_notches=False, show_darts=False)
    hidden.add(piece)
    hidden_svg = hidden.to_svg()
    assert 'class="hem-fold"' not in hidden_svg

    sheet_plain = Sheet(show_notches=False, show_darts=False)
    sheet_plain.add(piece)
    output = sheet_plain.save_tiled(tmp_path / "tiles", page="A4", pdf=False)
    tiled = output.svg_paths[0].read_text(encoding="utf-8")
    assert 'class="hem-fold"' in tiled

    dxf = sheet_plain.to_dxf()
    assert "\n8\nFOLD_LINE\n" in dxf
    assert "\n2\nFOLD_LINE\n" in dxf
