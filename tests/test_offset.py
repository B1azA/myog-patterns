"""Tests for seam allowance offsets, joins and cut-line edge cases."""

import numpy as np
import pytest

from myog_patterns import Piece


def square(style: str = "miter", allowance: float = 10.0, limit: float = 4.0):
    return (
        Piece(f"square_{style}", join_style=style, miter_limit=limit)
        .start((0, 0))
        .line_to((100, 0), allowance=allowance)
        .line_to((100, 100), allowance=allowance)
        .line_to((0, 100), allowance=allowance)
        .close(allowance=allowance)
    ).build()


def test_miter_join_produces_sharp_offset_corners():
    result = square("miter")
    assert not result.warnings
    for corner in ((110, -10), (110, 110), (-10, 110), (-10, -10)):
        assert any(np.allclose(point, corner) for point in result.cut)


def test_bevel_join_cuts_corners_with_straight_segments():
    result = square("bevel")
    assert not result.warnings
    assert any(np.allclose(point, (110, 0)) for point in result.cut)
    assert any(np.allclose(point, (100, -10)) for point in result.cut)
    assert not any(np.allclose(point, (110, -10)) for point in result.cut)


def test_round_join_samples_an_arc_around_each_corner():
    result = square("round")
    assert not result.warnings
    near = result.cut[
        (result.cut[:, 0] >= 100) & (result.cut[:, 1] <= 0)
        & (result.cut[:, 0] <= 110) & (result.cut[:, 1] >= -10)
    ]
    assert len(near) > 4
    assert np.allclose(np.linalg.norm(near - np.array([100.0, 0.0]), axis=1), 10.0, atol=1e-6)
    assert any(np.allclose(point, (100, -10)) for point in near)
    assert any(np.allclose(point, (110, 0)) for point in near)


def test_round_join_falls_back_to_miter_on_concave_corners():
    # L-shape notch corner is concave: a round join there would cut inside the allowance,
    # so the miter intersection is used instead.
    result = (
        Piece("l_round", join_style="round")
        .start((0, 0))
        .line_to((40, 0), allowance=5)
        .line_to((40, 20), allowance=5)
        .line_to((20, 20), allowance=5)
        .line_to((20, 40), allowance=5)
        .line_to((0, 40), allowance=5)
        .close(allowance=5)
    ).build()
    # concave patch corner is at (20, 20); miter point is (25, 25)
    assert any(np.allclose(point, (25, 25)) for point in result.cut)
    assert not result.warnings


def test_different_allowances_at_corner_give_straight_step():
    result = (
        Piece("step")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .line_to((100, 100), allowance=10)
        .line_to((0, 100), allowance=10)
        .close(allowance=10)
    ).build()
    assert any(np.allclose(point, (100, 0)) for point in result.cut)
    assert any(np.allclose(point, (110, 0)) for point in result.cut)
    assert not any(np.allclose(point, (110, -10)) for point in result.cut)


def test_smooth_joint_with_allowance_change_is_a_straight_step():
    result = (
        Piece("smooth_step")
        .start((0, 0))
        .line_to((50, 0), allowance=0)
        .line_to((100, 0), allowance=10)
        .line_to((100, 50), allowance=10)
        .line_to((0, 50), allowance=10)
        .close(allowance=10)
    ).build()
    cut = [tuple(np.round(point, 6)) for point in result.cut]
    index = cut.index((50.0, 0.0))
    assert cut[index + 1] == (50.0, -10.0)


def test_zero_allowance_cut_matches_stitch():
    result = square("miter", allowance=0.0)
    assert np.allclose(result.cut, result.stitch)


def test_miter_limit_falls_back_to_bevel_for_acute_corners():
    def triangle(limit: float):
        return (
            Piece("acute", miter_limit=limit)
            .start((0, 0))
            .line_to((100, 0), allowance=10)
            .line_to((0, 1), allowance=10)
            .close(allowance=10)
        ).build()

    limited = triangle(4.0)
    unlimited = triangle(1000.0)
    assert limited.size[0] < 140
    assert unlimited.size[0] > 500


def test_open_piece_offset_side_left_and_right():
    def strip(side: str):
        return (
            Piece("open_" + side, offset_side=side)
            .start((0, 0))
            .line_to((60, 0), allowance=4)
            .line_to((120, 0), allowance=4)
            .line_to((140, 20), allowance=2)
        ).build()

    left, right = strip("left"), strip("right")
    assert not left.closed and not right.closed
    assert np.allclose(left.cut[0], (0, -4))
    assert np.allclose(right.cut[0], (0, 4))
    assert not np.allclose(left.cut, right.cut)


def test_open_piece_with_round_join():
    result = (
        Piece("open_round", offset_side="left", join_style="round")
        .start((0, 0))
        .line_to((60, 0), allowance=4)
        .parabola_to((120, 0), sag=-8, allowance=4)
        .line_to((140, 20), allowance=2)
    ).build()
    assert not result.closed
    assert result.cut.shape[1] == 2 and len(result.cut) > 3
    assert not result.warnings


def test_cut_line_self_intersection_is_a_warning():
    result = (
        Piece("loop_warning")
        .start((20, 10))
        .line_to((180, 0), allowance=0)
        .biarc_to((180, 110), allowance=10)
        .line_to((30, 110), allowance=0)
        .close(allowance=10)
    ).build()
    assert any("self-intersects" in warning for warning in result.warnings)
    assert "warning:" in result.summary()


def test_allowance_larger_than_reflex_arc_radius_raises():
    piece = (
        Piece("collapse")
        .start((0, 0))
        .line_to((20, 0), allowance=5)
        .line_to((20, 10), allowance=5)
        .line_to((10, 10), allowance=5, corner_radius=8, corner_allowance=9)
        .line_to((10, 20), allowance=5)
        .line_to((0, 20), allowance=5)
        .close(allowance=5)
    )
    with pytest.raises(ValueError, match="too large for an arc with radius 8"):
        piece.build()


def test_convex_arc_cut_radius_grows_with_allowance():
    result = (
        Piece("pouch")
        .start((0, 0), corner_radius=20, corner_allowance=10)
        .line_to((120, 0), allowance=10, corner_radius=20)
        .line_to((120, 80), allowance=10, corner_radius=20)
        .line_to((0, 80), allowance=10, corner_radius=20)
        .close(allowance=10)
    ).build()
    # top-right cut corner is an arc of radius 20 + 10 around its stitch center (100, 20)
    near = result.cut[
        (result.cut[:, 0] >= 115) & (result.cut[:, 1] <= 5)
        & (result.cut[:, 0] <= 135) & (result.cut[:, 1] >= -15)
    ]
    assert len(near) > 4
    assert np.allclose(np.linalg.norm(near - np.array([100.0, 20.0]), axis=1), 30.0, atol=1e-6)
