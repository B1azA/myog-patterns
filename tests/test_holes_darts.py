"""Tests for holes/windows, darts and their SVG rendering."""

import math

import numpy as np
import pytest

from myog_patterns import Notch, Piece, Sheet
from myog_patterns.geometry import signed_area


def panel_piece() -> Piece:
    return (
        Piece("panel_hole", label="Panel with window")
        .start((0, 0))
        .line_to((200, 0), allowance=10, corner_radius=15)
        .line_to((200, 120), allowance=10, corner_radius=15)
        .line_to((0, 120), allowance=10, corner_radius=15)
        .close(allowance=10)
    )


def window_piece() -> Piece:
    return (
        Piece("window", label="Vinyl window")
        .start((60, 35))
        .line_to((140, 35), allowance=6, notches=[0.5])
        .line_to((140, 85), allowance=6, corner_radius=12)
        .line_to((60, 85), allowance=6, corner_radius=12)
        .close(allowance=6)
    )


def cover_piece() -> Piece:
    return (
        Piece("cover", label="Cover with darts")
        .start((0, 0))
        .line_to((160, 0), allowance=10, corner_radius=12)
        .line_to((160, 120), allowance=10, corner_radius=12)
        .line_to((0, 120), allowance=10, corner_radius=12)
        .close(allowance=10)
    )


# ------------------------------------------------------------------- holes


def test_hole_with_piece_contour_and_point_list():
    panel = panel_piece()
    panel.add_hole(window_piece())
    panel.add_hole([(20, 95), (35, 95), (35, 105), (20, 105)], allowance=3, label="handle")
    result = panel.build()
    assert len(result.holes) == 2
    window, handle = result.holes
    assert window.closed and window.label == "Vinyl window" and window.name == "window"
    assert handle.label == "handle"
    assert [edge.kind for edge in window.edges].count("fillet_arc") == 2
    assert [edge.allowance for edge in window.edges] == [6, 6, 6, 6, 6, 6]
    assert [edge.allowance for edge in handle.edges] == [3, 3, 3, 3]
    assert window.notches and window.notches[0].edge_letter == "A"
    assert handle.outward_sign == -1.0 and window.outward_sign == -1.0
    assert handle.area == pytest.approx(150)
    assert window.area == pytest.approx(80 * 50 - 2 * 12 * 12 + 0.5 * math.pi * 12 * 12, rel=1e-3)
    summary = result.summary()
    assert "hole 'Vinyl window'" in summary and "hole 'handle'" in summary
    assert not result.warnings


def test_hole_cut_line_is_offset_inward_for_both_orientations():
    def square_hole(points):
        panel = Piece("panel").start((0, 0)).line_to((100, 0), allowance=0).line_to((100, 100), allowance=0).line_to((0, 100), allowance=0).close(allowance=0)
        panel.add_hole(points, allowance=5, label="hole")
        return panel.build().holes[0]

    cw = square_hole([(20, 20), (60, 20), (60, 60), (20, 60)])
    ccw = square_hole([(20, 20), (20, 60), (60, 60), (60, 20)])
    for hole in (cw, ccw):
        assert abs(signed_area(hole.cut)) < abs(signed_area(hole.stitch))
        assert hole.cut.min(axis=0) == pytest.approx((25, 25))
        assert hole.cut.max(axis=0) == pytest.approx((55, 55))


def test_hole_allowance_override_and_join_style_override():
    window = window_piece()
    panel = panel_piece().add_hole(window, allowance=4, join_style="bevel", label="win")
    result = panel.build()
    hole = result.holes[0]
    assert hole.label == "win"
    assert hole.join_style == "bevel"
    assert all(edge.allowance == pytest.approx(4) for edge in hole.edges)
    # window corners have R=12 and allowance 4 -> cut arc radius 8 around the same centre
    arc = next(edge for edge in hole.edges if edge.kind == "fillet_arc")
    center = np.array(arc.info["center"])
    near = hole.cut[
        (hole.cut[:, 0] >= center[0]) & (hole.cut[:, 1] >= center[1])
        & (np.linalg.norm(hole.cut - center, axis=1) < 10)
    ]
    assert len(near) > 2
    assert np.allclose(np.linalg.norm(near - center, axis=1), 8.0, atol=1e-6)


def test_holes_support_notches_and_add_notches_later():
    panel = panel_piece().add_hole(window_piece())
    result = panel.build()
    hole = result.holes[0]
    hole.add_notch(2, at=0.5, label="mid-corner")
    assert len(hole.notches) == 2
    assert hole.notches[0].label is None and hole.notches[1].label == "mid-corner"


def test_hole_validation_errors():
    with pytest.raises(ValueError, match="closed Piece"):
        panel_piece().add_hole(Piece("open").start((0, 0)).line_to((10, 0)).line_to((10, 10)))
    with pytest.raises(ValueError, match="at least three"):
        panel_piece().add_hole([(10, 10), (20, 10)])
    with pytest.raises(ValueError, match="closed Piece or a sequence"):
        panel_piece().add_hole(42)
    with pytest.raises(ValueError, match="Hole label"):
        panel_piece().add_hole(window_piece(), label=5)
    with pytest.raises(ValueError, match="join_style"):
        panel_piece().add_hole(window_piece(), join_style="zigzag")
    with pytest.raises(ValueError, match="miter_limit"):
        panel_piece().add_hole(window_piece(), miter_limit=1.0)
    with pytest.raises(ValueError, match="allowance"):
        panel_piece().add_hole(window_piece(), allowance=-1)

    # nested holes are rejected right away
    contour_with_hole = panel_piece().add_hole([(10, 10), (20, 10), (20, 20), (10, 20)])
    with pytest.raises(ValueError, match="cannot contain other holes"):
        Piece("outer").add_hole(contour_with_hole)

    # hole crossing / outside the outline
    with pytest.raises(ValueError, match="crosses or touches the piece outline"):
        panel_piece().add_hole([(190, 20), (210, 20), (210, 50), (190, 50)]).build()
    with pytest.raises(ValueError, match="not inside the piece"):
        panel_piece().add_hole([(205, 20), (230, 20), (230, 50), (205, 50)]).build()
    with pytest.raises(ValueError, match="not inside the piece"):
        # lies in the cut-away area of the rounded bottom-left stitch corner
        panel_piece().add_hole([(0.5, 118.5), (2.5, 118.5), (2.5, 119.5), (0.5, 119.5)]).build()

    # overlapping / nested holes
    with pytest.raises(ValueError, match="overlap or are nested"):
        (
            panel_piece()
            .add_hole([(20, 20), (60, 20), (60, 60), (20, 60)], label="a")
            .add_hole([(50, 50), (90, 50), (90, 90), (50, 90)], label="b")
            .build()
        )
    with pytest.raises(ValueError, match="overlap or are nested"):
        (
            panel_piece()
            .add_hole([(20, 20), (80, 20), (80, 80), (20, 80)], label="outer")
            .add_hole([(40, 40), (50, 40), (50, 50), (40, 50)], label="inner")
            .build()
        )

    # holes on open pieces
    with pytest.raises(ValueError, match="only supported on closed pieces"):
        (
            Piece("open").start((0, 0)).line_to((100, 0), allowance=5)
            .add_hole([(20, -20), (40, -20), (40, -10), (20, -10)])
            .build()
        )

    # seam allowance too large for a rounded window corner (R=12, allowance 12)
    with pytest.raises(ValueError, match="too large for an arc with radius 12"):
        panel_piece().add_hole(window_piece(), allowance=12).build()


def test_hole_transforms_and_mirror_join():
    panel = panel_piece().add_hole(window_piece(), label="win")
    result = panel.build()
    moved = result.translated(10, -5)
    hole = moved.holes[0]
    assert hole.bounds[0] == pytest.approx((70, 30))
    assert hole.bounds[1] == pytest.approx((150, 80))

    rotated = result.rotated(90)
    assert rotated.holes[0].area == pytest.approx(result.holes[0].area)

    mirrored = result.mirrored("x", at=100)
    hole_m = mirrored.holes[0]
    assert hole_m.outward_sign == -result.holes[0].outward_sign
    assert hole_m.bounds[0] == pytest.approx((200 - 140, 35))
    assert hole_m.bounds[1] == pytest.approx((200 - 60, 85))
    # cut line still lies inside the hole after mirroring
    assert abs(signed_area(hole_m.cut)) < abs(signed_area(hole_m.stitch))


# ------------------------------------------------------------------- darts


def test_add_dart_by_depth_and_by_apex():
    result = cover_piece().build()
    top = result.add_dart(edge=0, at=0.5, width=24, depth=45, label="top dart")
    assert top.edge == 0 and top.edge_letter == "A"
    assert top.center == pytest.approx((74, 0))
    assert top.point_a == pytest.approx((62, 0)) and top.point_b == pytest.approx((86, 0))
    assert top.apex == pytest.approx((74, 45))  # top edge travels +x -> inward is +y
    assert top.depth == pytest.approx(45) and top.width == pytest.approx(24)
    assert top.leg_lengths == pytest.approx((math.hypot(12, 45), math.hypot(12, 45)))
    assert "dart A at 74.0 mm, width 24 mm, depth 45.0 mm 'top dart'" in result.summary()

    right = result.add_dart(edge=2, distance=48, width=16, apex=(140, 60), label="right dart")
    assert right.center == pytest.approx((160, 60))
    assert right.point_a == pytest.approx((160, 52)) and right.point_b == pytest.approx((160, 68))
    assert right.depth == pytest.approx(20)  # perpendicular distance from x=160 to apex x=140
    assert right.distance == pytest.approx(48) and right.edge_letter == "C"
    assert len(result.darts) == 2


def test_dart_on_curved_edge():
    result = (
        Piece("panel").start((0, 0)).line_to((100, 0), allowance=10)
        .parabola_to((100, 80), sag=10, allowance=10).line_to((0, 80), allowance=10).close(allowance=10)
    ).build()
    dart = result.add_dart(1, at=0.5, width=20, depth=30)
    # middle of the right parabola is at x=110, inward normal points left (-x)
    assert dart.center[0] == pytest.approx(110, abs=0.2)
    assert dart.apex[0] < dart.center[0] - 25
    assert dart.point_a[1] < dart.center[1] < dart.point_b[1]


def test_dart_on_open_piece_uses_offset_side():
    open_piece = (
        Piece("open", offset_side="right").start((0, 0)).line_to((100, 0), allowance=5).line_to((100, 40), allowance=5)
    ).build()
    # travel +x, offset_side right -> outward is +y, inward is -y
    dart = open_piece.add_dart(0, at=0.5, width=10, depth=12)
    assert dart.apex == pytest.approx((50, -12))
    assert dart.center == pytest.approx((50, 0))


def test_dart_validation_errors():
    result = cover_piece().build()
    with pytest.raises(ValueError, match="out of range"):
        result.add_dart(99, at=0.5, width=10, depth=10)
    with pytest.raises(ValueError, match="exactly one of 'at'"):
        result.add_dart(0, width=10, depth=10)
    with pytest.raises(ValueError, match="exactly one of 'at'"):
        result.add_dart(0, at=0.5, distance=10, width=10, depth=10)
    with pytest.raises(ValueError, match="exactly one of 'depth'"):
        result.add_dart(0, at=0.5, width=10)
    with pytest.raises(ValueError, match="exactly one of 'depth'"):
        result.add_dart(0, at=0.5, width=10, depth=10, apex=(50, 20))
    with pytest.raises(ValueError, match="width"):
        result.add_dart(0, at=0.5, width=0, depth=10)
    with pytest.raises(ValueError, match="width"):
        result.add_dart(0, at=0.5, width=float("nan"), depth=10)
    with pytest.raises(ValueError, match="fraction"):
        result.add_dart(0, at=1.5, width=10, depth=10)
    with pytest.raises(ValueError, match="outside edge"):
        result.add_dart(0, distance=500, width=10, depth=10)
    with pytest.raises(ValueError, match="does not fit inside edge"):
        result.add_dart(0, at=0.99, width=30, depth=10)
    with pytest.raises(ValueError, match="depth"):
        result.add_dart(0, at=0.5, width=10, depth=-5)
    with pytest.raises(ValueError, match="inner side"):
        result.add_dart(0, at=0.5, width=10, apex=(74, -20))
    with pytest.raises(ValueError, match="inside the piece"):
        result.add_dart(0, at=0.5, width=10, apex=(74, 200))
    with pytest.raises(ValueError, match="label"):
        result.add_dart(0, at=0.5, width=10, depth=10, label=5)
    assert result.darts == []


def test_dart_transforms_and_mirror_join():
    result = cover_piece().build()
    result.add_dart(edge=0, at=0.5, width=24, depth=45, label="top")

    moved = result.translated(10, 5)
    assert moved.darts[0].apex == pytest.approx((84, 50))
    assert moved.darts[0].point_a == pytest.approx((72, 5))

    rotated = result.rotated(90, origin=(0, 0))
    assert rotated.darts[0].apex == pytest.approx((-45, 74))

    mirrored = result.mirrored("x", at=80)
    assert mirrored.darts[0].apex == pytest.approx((86, 45))
    assert mirrored.darts[0].point_a == pytest.approx((98, 0))

    half = (
        Piece("half_dart", offset_side="left")
        .start((0, 0))
        .line_to((40, 0), allowance=0, notches=[0.5])
        .line_to((40, 60), allowance=0)
        .line_to((0, 60), allowance=0)
    )
    half_result = half.build()
    half_result.add_dart(edge=1, at=0.25, width=8, depth=10, label="d")
    full = half_result.mirror_join(axis="x", at=0)
    assert len(full.darts) == 2
    original, twin = full.darts
    assert original.edge == 1 and twin.edge == 4  # reversed mirrored edge index 2*3-1-1
    assert twin.edge_letter == "E"
    assert twin.at == pytest.approx(1 - original.at)
    assert twin.point_a == pytest.approx((-original.point_b[0], original.point_b[1]))
    assert twin.point_b == pytest.approx((-original.point_a[0], original.point_a[1]))
    assert twin.apex == pytest.approx((-original.apex[0], original.apex[1]))
    assert twin.label == "d"


# --------------------------------------------------------------------- SVG


def test_holes_and_darts_are_rendered(tmp_path):
    panel = panel_piece().add_hole(window_piece(), label="win")
    result = panel.build()
    result.add_dart(edge=0, at=0.5, width=20, depth=30, label="dart one")
    sheet = Sheet(title="Holes and darts", show_edge_labels=True, show_length_table=True)
    sheet.add(result)
    text = sheet.save(tmp_path / "holes_darts.svg").read_text(encoding="utf-8")
    for token in ("hole-cut", "hole-stitch", "hole-notch", 'class="dart"', 'class="dart-center"', "dart one", "H1.A"):
        assert token in text, token

    plain = Sheet(show_darts=False, show_notches=False)
    plain.add(result)
    plain_text = plain.save(tmp_path / "plain.svg").read_text(encoding="utf-8")
    assert 'class="dart"' not in plain_text and "dart one" not in plain_text
    assert "hole-cut" in plain_text
