"""Tests for Piece building, corners, metadata, notches and validation."""

import math

import numpy as np
import pytest

from myog_patterns import Notch, Piece, edge_letter


def bag_panel_piece() -> Piece:
    return (
        Piece("bag_panel", label="Bag panel")
        .start((30, 0))
        .line_to((180, 0), allowance=0)
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10)
    )


def build_panel() -> Piece:
    return (
        Piece("panel", label="All curves panel", tolerance=0.01)
        .start((20, 20), corner_radius=8, corner_allowance=10)
        .line_to((120, 20), allowance=0, corner_radius=20, corner_allowance=10, label="top")
        .line_to((150, 50), allowance=10, label="diagonal")
        .tangent_arc_to((150, 90), allowance=10, label="tangent arc")
        .biarc_to((90, 100), allowance=10, split=0.5, label="biarc")
        .line_to((40, 100), allowance=10, label="bottom")
        .parabola_to((40, 40), sag=10, allowance=10, label="left parabola")
        .close(allowance=10, label="closing edge")
    )


# ---------------------------------------------------------------- basic build


def test_bag_panel_rounds_corner_and_offsets():
    result = bag_panel_piece().build()
    assert result.closed and not result.warnings
    assert [edge.kind for edge in result.edges] == ["line", "parabola", "line", "fillet_arc", "line"]
    assert [edge.allowance for edge in result.edges] == [0, 10, 0, 10, 10]
    fillet = result.edges[3]
    assert fillet.info["radius"] == pytest.approx(30)
    assert fillet.info["center"] == pytest.approx((60, 80))
    assert fillet.info["sweep_deg"] == pytest.approx(90)
    assert np.allclose(fillet.start, (60, 110)) and np.allclose(fillet.end, (30, 80))
    # line -> fillet arc and fillet arc -> closing line are smooth
    assert result.joints[2].smooth and result.joints[3].smooth
    # non-smooth joints: line->parabola, parabola->line, closing corner
    assert [round(j.kink_deg) for j in result.joints if not j.smooth] == [70, 70, 90]
    # closed loops do not repeat the first point
    assert not np.allclose(result.stitch[0], result.stitch[-1])
    assert not np.allclose(result.cut[0], result.cut[-1])
    assert result.area / 100.0 == pytest.approx(170.38, abs=0.05)
    low, high = result.bounds
    assert low[1] < 0 and high[0] > 180  # cut line extends outside the stitch line
    assert "Piece 'bag_panel'" in result.summary()


def test_piece_with_every_connection_type_and_labels():
    result = build_panel().build()
    kinds = [edge.kind for edge in result.edges]
    assert kinds.count("fillet_arc") == 2
    assert {"line", "parabola", "tangent_arc", "biarc"} <= set(kinds)
    names = {edge.name for edge in result.edges}
    assert {"top", "diagonal", "tangent arc", "biarc", "bottom", "left parabola", "closing edge"} <= names
    ta = next(edge for edge in result.edges if edge.kind == "tangent_arc")
    assert ta.info["radius"] == pytest.approx(28.284271, rel=1e-5)
    assert ta.info["sweep_deg"] == pytest.approx(90)
    bi = next(edge for edge in result.edges if edge.kind == "biarc")
    assert len(bi.info["radii"]) == 2 and len(bi.info["sweeps_deg"]) == 2
    assert bi.info["split"] == 0.5
    par = next(edge for edge in result.edges if edge.kind == "parabola")
    assert par.info["sag"] == 10
    assert all(edge.letter == edge_letter(edge.index) for edge in result.edges)
    assert result.size[0] > 0 and result.size[1] > 0 and result.area > 0
    assert any(j.smooth for j in result.joints) and any(not j.smooth for j in result.joints)


def test_edge_letter_sequence():
    assert edge_letter(0) == "A"
    assert edge_letter(25) == "Z"
    assert edge_letter(26) == "AA"
    assert edge_letter(27) == "AB"
    assert edge_letter(701) == "ZZ"
    assert edge_letter(702) == "AAA"
    with pytest.raises(ValueError):
        edge_letter(-1)


def test_catenary_connection_is_built_and_offset():
    piece = (
        Piece("tarp")
        .start((0, 0))
        .catenary_to((100, 0), sag=10, allowance=5)
        .line_to((100, 60), allowance=5)
        .line_to((0, 60), allowance=5)
        .close(allowance=5)
    )
    result = piece.build()
    cat = next(edge for edge in result.edges if edge.kind == "catenary")
    assert cat.info["sag"] == 10 and cat.length > 100
    assert not result.warnings
    # stitch bulges up (negative y); the cut line is 5 mm further up near the bulge
    assert result.stitch[:, 1].min() < -9.9
    assert result.cut[:, 1].min() < result.stitch[:, 1].min() - 4.5
    # the other outer sides are expanded too
    assert result.cut[:, 1].max() == pytest.approx(65, abs=1e-6) and result.cut[:, 0].min() < -4


def test_negative_sag_parabola_bulges_right_of_travel():
    result = Piece("p").start((0, 0)).parabola_to((100, 0), sag=-10, allowance=0).close(allowance=0).build()
    assert result.stitch[:, 1].max() == pytest.approx(10, abs=0.1)
    assert result.stitch[:, 1].min() == pytest.approx(0)


def test_closed_piece_is_offset_outward_for_either_orientation():
    clockwise = (
        Piece("cw").start((0, 0)).line_to((100, 0), allowance=10).line_to((100, 60), allowance=10)
        .line_to((0, 60), allowance=10).close(allowance=10)
    ).build()
    counter = (
        Piece("ccw").start((0, 0)).line_to((0, 60), allowance=10).line_to((100, 60), allowance=10)
        .line_to((100, 0), allowance=10).close(allowance=10)
    ).build()
    assert np.allclose(clockwise.bounds[0], (-10, -10)) and np.allclose(clockwise.bounds[1], (110, 70))
    assert np.allclose(counter.bounds[0], (-10, -10)) and np.allclose(counter.bounds[1], (110, 70))


def test_auto_close_by_returning_to_start_point():
    result = (
        Piece("auto_close")
        .start((0, 0))
        .line_to((30, 0), allowance=5)
        .line_to((30, 30), allowance=5, corner_radius=6)
        .line_to((0, 0), allowance=5)
    ).build()
    assert result.closed and len(result.edges) == 4


def test_multiple_labels_on_separate_pieces_are_independent():
    one = Piece("one").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close()
    two = Piece("two").start((0, 0)).line_to((20, 0)).line_to((20, 20)).close()
    assert one.build().edges[0].length == pytest.approx(10)
    assert two.build().edges[0].length == pytest.approx(20)


# ------------------------------------------------------------------- corners


def test_rounded_pouch_all_corners_smooth_and_inherit_allowance():
    result = (
        Piece("pouch")
        .start((0, 0), corner_radius=20, corner_allowance=10)
        .line_to((120, 0), allowance=10, corner_radius=20)
        .line_to((120, 80), allowance=10, corner_radius=20)
        .line_to((0, 80), allowance=10, corner_radius=20)
        .close(allowance=10)
    ).build()
    assert all(joint.smooth for joint in result.joints)
    assert len(result.edges) == 8
    arcs = [edge for edge in result.edges if edge.kind == "fillet_arc"]
    assert len(arcs) == 4 and all(edge.info["radius"] == pytest.approx(20) for edge in arcs)
    assert all(edge.allowance == pytest.approx(10) for edge in result.edges)
    low, high = result.bounds
    assert np.allclose(high - low, (140, 100))


@pytest.mark.parametrize("angle_deg", [30, 60, 90, 120, 150])
def test_fillet_corner_various_angles(angle_deg):
    theta = math.radians(angle_deg)
    start = (-100.0, 0.0)
    corner = (0.0, 0.0)
    outgoing = np.array([-math.cos(theta), math.sin(theta)]) * 100.0
    result = (
        Piece("corner")
        .start(start)
        .line_to(corner, allowance=5, corner_radius=10)
        .line_to(tuple(outgoing), allowance=5)
        .close(allowance=5)
    ).build()
    arc = next(edge for edge in result.edges if edge.kind == "fillet_arc")
    assert arc.info["sweep_deg"] == pytest.approx(180 - angle_deg)
    index = result.edges.index(arc)
    assert result.joints[index - 1].smooth and result.joints[index].smooth
    assert not result.warnings


def test_reflex_corner_rounding_and_inherited_allowance():
    result = (
        Piece("l_shape")
        .start((0, 0))
        .line_to((20, 0), allowance=5)
        .line_to((20, 10), allowance=5)
        .line_to((10, 10), allowance=5, corner_radius=8)
        .line_to((10, 20), allowance=5)
        .line_to((0, 20), allowance=5)
        .close(allowance=5)
    ).build()
    arc = next(edge for edge in result.edges if edge.kind == "fillet_arc")
    assert arc.info["center"] == pytest.approx((18, 18))
    assert arc.info["sweep_deg"] == pytest.approx(-90)
    assert arc.allowance == pytest.approx(5)  # inherited from incoming edge
    assert result.joints[2].smooth and result.joints[3].smooth
    # the cut arc of a reflex corner has radius R - allowance = 3
    distances = np.linalg.norm(result.cut - np.array([18.0, 18.0]), axis=1)
    assert np.any(np.abs(distances - 3.0) < 1e-6)


def test_explicit_corner_allowance_overrides_inheritance():
    result = (
        Piece("l_shape")
        .start((0, 0))
        .line_to((20, 0), allowance=5)
        .line_to((20, 10), allowance=5)
        .line_to((10, 10), allowance=5, corner_radius=8, corner_allowance=2)
        .line_to((10, 20), allowance=5)
        .line_to((0, 20), allowance=5)
        .close(allowance=5)
    ).build()
    arc = next(edge for edge in result.edges if edge.kind == "fillet_arc")
    assert arc.allowance == pytest.approx(2)


def _two_corner_piece(notches=None) -> Piece:
    # The vertical edge (70, 0) -> (70, 30) is 30 mm long and both of its
    # 90-degree corners are rounded with R=15, so the line is fully consumed.
    return (
        Piece("exact")
        .start((0, 0))
        .line_to((70, 0), allowance=0, corner_radius=15)
        .line_to((70, 30), allowance=0, corner_radius=15, notches=notches)
        .line_to((0, 30), allowance=0, corner_radius=15)
        .close(allowance=0)
    )


def test_corner_radius_that_fits_exactly_consumes_the_line():
    result = _two_corner_piece().build()
    kinds = [edge.kind for edge in result.edges]
    assert kinds.count("fillet_arc") == 3
    assert not result.warnings
    # the two arcs at the consumed line meet directly and are tangent-continuous
    first_arc = kinds.index("fillet_arc")
    assert kinds[first_arc + 1] == "fillet_arc"
    assert result.joints[first_arc].smooth


def test_notches_on_consumed_edge_are_dropped_with_warning():
    result = _two_corner_piece(notches=[0.5]).build()
    assert any("notches were dropped" in warning for warning in result.warnings)
    assert not result.notches


# ------------------------------------------------------------------- notches


def test_notches_from_connection_specs_on_all_edge_types():
    result = (
        Piece("notched")
        .start((0, 0))
        .line_to((100, 0), allowance=10, notches=[0.5, Notch(distance=25, label="strap")])
        .parabola_to((100, 80), sag=10, allowance=10, notches=[Notch(at=0.5, label="bulge")])
        .catenary_to((0, 80), sag=-10, allowance=10, notches=[Notch(at=0.25)])
        .close(allowance=10, notches=[Notch(distance=12, label="fold-mark")])
    ).build()
    assert [(n.edge_letter, n.label) for n in result.notches] == [
        ("A", None),
        ("A", "strap"),
        ("B", "bulge"),
        ("C", None),
        ("D", "fold-mark"),
    ]
    first, second, third, fourth, fifth = result.notches
    assert first.point == pytest.approx((50, 0))
    assert second.point == pytest.approx((25, 0))
    assert second.distance == pytest.approx(25)
    # top edge travels +x, outward is up (-y)
    assert first.normal == pytest.approx((0, -1))
    # parabola at halfway is at x=100, bulging by 10 to the left of travel (travel +y -> left is +x)
    assert third.point == pytest.approx((110, 40), abs=0.2)
    assert third.normal[0] > 0.9  # outward to the right (+x)
    # catenary at 25% along a left-going edge is in the left half
    assert fourth.point[0] > 75
    assert fourth.normal[1] > 0.5  # outward is down (+y)
    # closing edge (0, 80) -> (0, 0) travels up; outward is left (-x); 12 mm from start = y 68
    assert fifth.point == pytest.approx((0, 68))
    assert fifth.normal == pytest.approx((-1, 0))
    assert "notch A at 25.0 mm" in result.summary()
    assert "strap" in result.summary()


def test_add_notch_on_build_result():
    result = bag_panel_piece().build()
    notch = result.add_notch(1, at=0.5, label="mid arc")
    assert notch.edge == 1 and notch.edge_letter == "B"
    assert notch.point[0] > 180  # parabola bulges out to the right
    assert notch.normal[0] > 0
    second = result.add_notch(4, distance=20, label="bottom")
    assert second.edge == 4
    assert second.distance == pytest.approx(20)
    assert second.point == pytest.approx((30, 60))
    assert second.normal == pytest.approx((-1, 0))
    assert len(result.notches) == 2
    assert "mid arc" in result.summary()


def test_notch_validation_errors():
    with pytest.raises(ValueError, match="exactly one"):
        Notch()
    with pytest.raises(ValueError, match="exactly one"):
        Notch(at=0.5, distance=10)
    with pytest.raises(ValueError, match="fraction"):
        Notch(at=1.2)
    with pytest.raises(ValueError, match="non-negative"):
        Notch(distance=-1)
    with pytest.raises(ValueError, match="label"):
        Notch(at=0.5, label=123)
    with pytest.raises(ValueError, match="notches must contain"):
        Piece("p").start((0, 0)).line_to((10, 0), notches=["mid"])

    result = bag_panel_piece().build()
    with pytest.raises(ValueError, match="out of range"):
        result.add_notch(99, at=0.5)
    with pytest.raises(ValueError, match="exactly one"):
        result.add_notch(0, at=0.5, distance=3)
    with pytest.raises(ValueError, match="fraction"):
        result.add_notch(0, at=1.5)
    with pytest.raises(ValueError, match="outside edge"):
        result.add_notch(0, distance=200)
    with pytest.raises(ValueError, match="outside edge"):
        Piece("p").start((0, 0)).line_to((50, 0), notches=[Notch(distance=60)]).close().build()


# ------------------------------------------------------------------ metadata


def test_piece_metadata_and_fold_edges():
    piece = (
        Piece(
            "half",
            label="Half pouch",
            qty=2,
            on_fold=True,
            material="silnylon",
            note="Add strap loops",
            grainline="vertical",
        )
        .start((0, 0))
        .line_to((50, 0), allowance=10)
        .line_to((50, 60), allowance=10, corner_radius=10)
        .line_to((0, 60), allowance=10)
        .close(allowance=0, fold=True)
    )
    result = piece.build()
    assert result.qty == "Cut 2x"
    assert result.on_fold is True
    assert result.material == "silnylon"
    assert result.note == "Add strap loops"
    assert result.grainline == "vertical"
    assert result.edges[-1].fold is True
    assert [edge.fold for edge in result.edges[:-1]] == [False, False, False, False]
    summary = result.summary()
    for token in ("quantity: Cut 2x", "material: silnylon", "cut on fold", "grainline: vertical", "note: Add strap loops", "fold"):
        assert token in summary


def test_metadata_normalization_and_validation():
    default = Piece("p").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close().build()
    assert default.qty is None and default.on_fold is False and default.material is None
    assert default.note is None and default.grainline is None

    text_qty = Piece("a", qty="  Cut 4x  ").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close().build()
    assert text_qty.qty == "Cut 4x"
    horizontal = Piece("h", grainline="h").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close().build()
    assert horizontal.grainline == "horizontal"
    assert Piece("v", grainline="v").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close().build().grainline == "vertical"

    for kwargs in ({"qty": 0}, {"qty": True}, {"qty": 2.5}, {"grainline": "diagonal"}, {"material": 5}, {"note": 5}):
        with pytest.raises(ValueError):
            Piece("bad", **kwargs)
    assert Piece("empty", qty="", material="", note="  ").qty is None


# -------------------------------------------------------------------- errors


def test_builder_and_option_validation_errors():
    with pytest.raises(ValueError, match="name"):
        Piece("")
    with pytest.raises(ValueError, match="join_style"):
        Piece("e", join_style="zigzag")
    with pytest.raises(ValueError, match="miter_limit"):
        Piece("e", miter_limit=1.0)
    with pytest.raises(ValueError, match="tolerance"):
        Piece("e", tolerance=0.0)
    with pytest.raises(ValueError, match="offset_side"):
        Piece("e", offset_side="up")
    with pytest.raises(ValueError, match="start"):
        Piece("e").line_to((10, 0))
    with pytest.raises(ValueError, match="start"):
        Piece("e").close()
    with pytest.raises(ValueError, match="start"):
        Piece("e").build()
    with pytest.raises(ValueError, match="no connections"):
        Piece("e").start((0, 0)).build()
    with pytest.raises(ValueError, match="already been called"):
        Piece("e").start((0, 0)).start((1, 1))
    with pytest.raises(ValueError, match="allowance"):
        Piece("e").start((0, 0)).line_to((10, 0), allowance=-1)
    with pytest.raises(ValueError, match="corner_allowance"):
        Piece("e").start((0, 0)).line_to((10, 0), corner_allowance=2)
    with pytest.raises(ValueError, match="corner_radius"):
        Piece("e").start((0, 0)).line_to((10, 0), corner_radius=-1)
    with pytest.raises(ValueError, match="repeats the previous point"):
        Piece("e").start((0, 0)).line_to((0, 0))
    with pytest.raises(ValueError, match="split"):
        Piece("e").start((0, 0)).line_to((10, 0)).biarc_to((10, 10), split=1.0)
    with pytest.raises(ValueError, match="finite"):
        Piece("e").start((0, 0)).parabola_to((10, 0), sag=float("nan"))
    with pytest.raises(ValueError, match="finite"):
        Piece("e").start((0, 0)).catenary_to((10, 0), sag=float("inf"))

    piece = Piece("e").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close()
    with pytest.raises(ValueError, match="already closed"):
        piece.close()
    with pytest.raises(ValueError, match="already closed"):
        piece.line_to((0, 5))


def test_geometry_validation_errors():
    # corner radius larger than adjacent edges
    with pytest.raises(ValueError, match="too large"):
        (
            Piece("e").start((0, 0), corner_radius=20).line_to((10, 0)).line_to((10, 10))
            .line_to((0, 10)).close().build()
        )
    # corner rounding only between two straight lines
    with pytest.raises(ValueError, match="only supported between two straight lines"):
        (
            Piece("e").start((0, 0)).parabola_to((10, 0), sag=2, corner_radius=5)
            .line_to((20, 10)).close().build()
        )
    with pytest.raises(ValueError, match="only supported between two straight lines"):
        (
            Piece("e").start((0, 0)).line_to((10, 0)).line_to((10, 10), corner_radius=2)
            .catenary_to((0, 10), sag=2).close().build()
        )
    # tangent arc target on the start tangent line
    with pytest.raises(ValueError, match="lies on the start tangent line"):
        (
            Piece("e").start((0, 0)).line_to((5, 0)).tangent_arc_to((10, 0))
            .line_to((10, 10)).close().build()
        )
    # cyclic tangent dependency (no line/parabola/catenary anchor)
    with pytest.raises(ValueError, match="cyclic dependency"):
        (
            Piece("e").start((0, 0)).tangent_arc_to((10, 5)).tangent_arc_to((5, 12))
            .tangent_arc_to((0, 0)).build()
        )
    with pytest.raises(ValueError, match="cyclic dependency"):
        Piece("e").start((0, 0)).biarc_to((10, 0)).biarc_to((0, 10)).biarc_to((0, 0)).build()
    # open pieces need a preceding/following edge for tangent-based connections
    with pytest.raises(ValueError, match="no previous edge"):
        Piece("e").start((0, 0)).biarc_to((10, 5)).line_to((10, 10)).build()
    with pytest.raises(ValueError, match="no previous edge"):
        Piece("e").start((0, 0)).tangent_arc_to((10, 5)).line_to((10, 10)).build()
    with pytest.raises(ValueError, match="needs a following edge"):
        Piece("e").start((0, 0)).line_to((10, 0)).biarc_to((10, 10)).build()
    # corner radius at start/end of an open piece
    with pytest.raises(ValueError, match="only supported for closed"):
        Piece("e").start((0, 0), corner_radius=5).line_to((10, 0)).line_to((10, 10)).build()
    with pytest.raises(ValueError, match="no outgoing edge"):
        Piece("e").start((0, 0)).line_to((10, 0)).line_to((10, 10), corner_radius=5).build()
    # corner at the start point must be set on start()
    with pytest.raises(ValueError, match="start point"):
        Piece("e").start((0, 0)).line_to((10, 0)).line_to((0, 0), corner_radius=3)
    # closing without any connection
    with pytest.raises(ValueError, match="at least one connection"):
        Piece("e").start((0, 0)).close()
