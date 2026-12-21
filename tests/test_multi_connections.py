import math

import numpy as np
import pytest

from myog_patterns import Piece, build_from_spec, piece_to_spec
from myog_patterns.curves import spline_curve


def _rect_after(piece: Piece) -> Piece:
    return piece.line_to((60, 40)).line_to((0, 40)).close()


def test_arc_auto_and_explicit_radius_sides_and_large_arc() -> None:
    auto = Piece("arc_auto").start((0, 0)).arc_to((40, 0), side="left").line_to((40, 20)).close().build()
    edge = auto.edges[0]
    assert edge.kind == "arc"
    assert edge.info["radius"] == pytest.approx(20.0)
    assert edge.info["sweep_deg"] == pytest.approx(180.0)
    assert edge.points[len(edge.points) // 2][1] == pytest.approx(-20.0)
    right = Piece("arc_right").start((0, 0)).arc_to((40, 0), radius=25, side="right").line_to((40, 20)).close().build()
    assert right.edges[0].info["sweep_deg"] < 0
    assert right.edges[0].points[len(right.edges[0].points) // 2][1] > 0
    large = Piece("large").start((0, 0)).arc_to((40, 0), radius=25, side="left", large_arc=True).line_to((40, 20)).close().build()
    assert abs(large.edges[0].info["sweep_deg"]) > 180.0
    with pytest.raises(ValueError, match="half the chord"):
        Piece("bad").start((0, 0)).arc_to((40, 0), radius=10).line_to((40, 20)).close().build()


def test_polyline_spline_and_arc3_build_with_allowance_and_roundtrip() -> None:
    poly = (
        Piece("poly")
        .start((0, 0))
        .polyline_to([(30, 0), (30, 20), (60, 20)], bend_radius=5, allowance=1.5)
        .line_to((60, 40))
        .line_to((0, 40))
        .close(allowance=1.5)
        .build()
    )
    assert poly.edges[0].kind == "polyline"
    assert poly.edges[0].info["bend_radius"] == pytest.approx(5.0)
    assert len(poly.edges[0].points) > 3
    assert poly.cut.shape[0] > 4

    sharp = (
        Piece("sharp", join_style="bevel")
        .start((0, 0))
        .polyline_to([(30, 0), (30, 30)], bend_radius=0, allowance=2)
        .line_to((0, 30))
        .close(allowance=2)
        .build()
    )
    assert sharp.edges[0].kind == "polyline"
    assert sharp.cut.shape[0] >= 4

    spline = (
        Piece("spline")
        .start((0, 0))
        .spline_to([(30, 15), (60, 0), (90, 20)], tension=0.5, allowance=2)
        .line_to((90, 60))
        .close()
        .build()
    )
    assert spline.edges[0].kind == "spline"
    assert spline.edges[0].info["tension"] == pytest.approx(0.5)
    # passes through the waypoints
    pts = spline.edges[0].points
    for target in ((30, 15), (60, 0), (90, 20)):
        assert np.min(np.linalg.norm(pts - np.array(target), axis=1)) < 1e-6
    loose = (
        Piece("loose")
        .start((0, 0))
        .spline_to([(30, 15), (60, 0)], tension=0.0)
        .line_to((60, 40))
        .line_to((0, 40))
        .close()
        .build()
    )
    tight = (
        Piece("tight")
        .start((0, 0))
        .spline_to([(30, 15), (60, 0)], tension=1.0)
        .line_to((60, 40))
        .line_to((0, 40))
        .close()
        .build()
    )
    assert loose.edges[0].length != pytest.approx(tight.edges[0].length)

    arc3 = (
        Piece("arc3")
        .start((0, 0))
        .arc3_to((20, -20), (40, 0))
        .line_to((40, 40))
        .line_to((0, 40))
        .close()
        .build()
    )
    assert arc3.edges[0].kind == "arc3"
    assert arc3.edges[0].info["radius"] == pytest.approx(20.0)
    assert arc3.edges[0].info["sweep_deg"] == pytest.approx(180.0)
    with pytest.raises(ValueError, match="non-collinear"):
        Piece("collinear").start((0, 0)).arc3_to((10, 0), (20, 0)).line_to((20, 10)).close().build()

    builder = (
        Piece("spec")
        .start((0, 0))
        .polyline_to([(20, 0), (20, 20)], bend_radius=3, allowance=1)
        .spline_to([(40, 30), (60, 20)], tension=0.3, allowance=1)
        .arc_to((80, 20), radius=15, side="right", allowance=1)
        .arc3_to((90, 40), (80, 60))
        .line_to((0, 60))
        .close()
    )
    spec = piece_to_spec(builder)
    kinds = [item["type"] for item in spec["connections"]]
    assert kinds == ["polyline", "spline", "arc", "arc3", "line", "close"]
    assert spec["connections"][0]["to"] == ["B", "C"]
    rebuilt = build_from_spec(spec)
    original = builder.build()
    assert [edge.kind for edge in rebuilt.edges] == [edge.kind for edge in original.edges]
    assert rebuilt.edges[0].length == pytest.approx(original.edges[0].length, rel=1e-4)
    assert rebuilt.edges[1].length == pytest.approx(original.edges[1].length, rel=1e-4)


def test_multi_point_connections_validate_waypoints() -> None:
    with pytest.raises(ValueError, match="zero-length"):
        Piece("dup").start((0, 0)).polyline_to([(10, 0), (10, 0)])
    with pytest.raises(ValueError, match="bend_radius"):
        Piece("bend").start((0, 0)).polyline_to([(10, 0), (20, 0)], bend_radius=-1)
    with pytest.raises(ValueError, match="tension"):
        Piece("tension").start((0, 0)).spline_to([(10, 0)], tension=2)
    with pytest.raises(ValueError, match="bend_radius"):
        Piece("too_big").start((0, 0)).polyline_to([(5, 0), (5, 10)], bend_radius=10).line_to((0, 10)).close().build()


def test_trimmed_polyline_keeps_sharp_corners_and_clean_allowance_line() -> None:
    from myog_patterns.curves import PolylineCurve, trim_curve

    curve = PolylineCurve([(0, 0), (50, 0), (50, 50), (100, 50)], kind="polyline")
    trimmed = trim_curve(curve, 5, 5)
    assert isinstance(trimmed, PolylineCurve)
    assert trimmed.points.tolist() == [[5.0, 0.0], [50.0, 0.0], [50.0, 50.0], [95.0, 50.0]]

    # A connection corner radius trims the end of the polyline; the allowance
    # line must still join every internal bend instead of zigzagging.
    piece = (
        Piece("trimmed")
        .start((-20, 0))
        .line_to((0, 0), allowance=10)
        .polyline_to(
            [(50, 30), (45, 70), (90, 75), (130, 70), (125, 35), (160, 20)],
            bend_radius=0,
            allowance=10,
            corner_radius=8,
        )
        .line_to((160, 120))
        .line_to((-20, 120))
        .close(allowance=10)
        .build()
    )
    assert piece.edges[1].kind == "polyline"
    assert piece.edges[1].info.get("trimmed") is None
    # The cut line must not backtrack across the polyline corners.
    assert piece.cut.shape[0] < 40
    assert not any("self-intersects" in warning for warning in piece.warnings)


def test_spline_offset_removes_tight_inner_loops() -> None:
    from myog_patterns.offset import offset_curve
    from myog_patterns.geometry import has_self_intersection

    tight = spline_curve(
        [(0, 0), (50, 40), (55, 80), (95, 85), (130, 80), (125, 20), (165, 0)],
        tension=0.5,
        tol=0.02,
    )
    for side in (1.0, -1.0):
        offset = offset_curve(tight, 10.0, side, 0.02)
        assert not has_self_intersection(offset.points, False)
        assert np.all(np.isfinite(offset.points))


def test_rounded_polyline_offset_handles_allowance_larger_than_bend_radius() -> None:
    from myog_patterns.curves import RoundedPolylineCurve
    from myog_patterns.offset import offset_curve
    from myog_patterns.geometry import has_self_intersection

    points = [
        (0, 0),
        (100, 0),
        (100, 60),
        (140, 60),
        (140, 120),
        (40, 120),
        (40, 80),
        (0, 80),
    ]
    piece = (
        Piece("rounded", join_style="miter")
        .start((0, 0))
        .polyline_to(points[1:], bend_radius=5, allowance=10)
        .close(allowance=10)
        .build()
    )
    assert not has_self_intersection(piece.cut, True)
    assert not any("self-intersects" in warning for warning in piece.warnings)
    curve = RoundedPolylineCurve(
        [(0, 0), (10, 0)],
        [(1, 0), (1, 0)],
        5,
        [{"type": "line", "start": np.array([0.0, 0.0]), "end": np.array([10.0, 0.0]), "dir": np.array([1.0, 0.0])}],
    )
    assert offset_curve(curve, 10.0, 1.0, 0.02).points.shape == (2, 2)
