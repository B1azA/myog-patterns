"""Tests for BuildResult.length_between path measurement."""

import numpy as np
import pytest

from myog_patterns import Piece


def rectangle(closed: bool = True) -> Piece:
    piece = Piece("rect").start((0, 0)).line_to((100, 0), allowance=0)
    if closed:
        return piece.line_to((100, 50), allowance=0).line_to((0, 50), allowance=0).close(allowance=0)
    return piece.line_to((100, 50), allowance=0)


def test_rectangle_lengths_between_points_and_edges() -> None:
    result = rectangle().build()
    # Adjacent corners along edge A (bottom, 100 long).
    assert result.length_between((0, 0), (100, 0), "A") == pytest.approx(100.0)
    # Interior points on the same edge.
    assert result.length_between((20, 0), (70, 0), "A") == pytest.approx(50.0)
    # Closed piece: picking edge B selects the complement path (B+C+D).
    assert result.length_between((0, 0), (100, 0), "B") == pytest.approx(50.0 + 100.0 + 50.0)
    # From a corner to an interior point of the opposite edge via C.
    assert result.length_between((0, 50), (40, 0), "A") == pytest.approx(40.0 + 50.0)
    assert result.length_between((0, 50), (40, 0), "B") == pytest.approx(60.0 + 100.0 + 50.0)
    # Index selection also works.
    assert result.length_between((0, 0), (100, 50), 1) == pytest.approx(100.0 + 50.0)


def test_between_points_on_same_edge_uses_direct_or_complement() -> None:
    result = rectangle().build()
    assert result.length_between((70, 0), (20, 0), "A") == pytest.approx(50.0)
    assert result.length_between((70, 0), (20, 0), "B") == pytest.approx(200.0 + 50.0)


def test_open_piece_has_single_path() -> None:
    result = rectangle(closed=False).build()
    assert result.length_between((10, 0), (80, 0), "A") == pytest.approx(70.0)
    assert result.length_between((10, 0), (100, 25), "B") == pytest.approx(90.0 + 25.0)
    with pytest.raises(ValueError, match="not on the path"):
        result.length_between((10, 0), (80, 0), "B")


def test_rounded_corner_points_project_onto_fillet() -> None:
    piece = (
        Piece("rounded")
        .start((0, 0))
        .line_to((100, 0), allowance=0, corner_radius=10)
        .line_to((100, 50), allowance=0)
        .line_to((0, 50), allowance=0)
        .close(allowance=0)
    )
    result = piece.build()
    length = result.length_between((0, 0), (100, 0), "A")
    # Edge A is trimmed near the rounded corner and reaches the fillet midpoint.
    assert 90.0 < length < 100.0
    assert length == pytest.approx(result.edge_length(0) + result.edges[1].length / 2.0)


def test_invalid_edge_reports_available_letters() -> None:
    result = rectangle().build()
    with pytest.raises(ValueError, match="available edges"):
        result.length_between((0, 0), (100, 0), "Z")
