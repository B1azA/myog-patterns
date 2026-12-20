"""Tests for corner rounding between curves (line-curve and curve-curve)."""

import math

import numpy as np
import pytest

from myog_patterns import Catenary, CircularArc, Line, Parabola, Piece, SampledCurve, TangentArc
from myog_patterns.curves import trim_curve
from myog_patterns.fillets import fit_curve_fillet
from myog_patterns.geometry import norm


def test_line_to_parabola_and_back_panel():
    piece = (
        Piece("panel", label="Curve corners")
        .start((30, 0))
        .line_to((180, 0), allowance=10, corner_radius=20)
        .parabola_to((180, 110), sag=10, allowance=10, corner_radius=20)
        .line_to((30, 110), allowance=10)
        .close(allowance=10)
    )
    result = piece.build()
    kinds = [edge.kind for edge in result.edges]
    assert kinds == ["line", "fillet_arc", "parabola", "fillet_arc", "line", "line"]
    arcs = [edge for edge in result.edges if edge.kind == "fillet_arc"]
    assert len(arcs) == 2 and all(arc.info["radius"] == pytest.approx(20) for arc in arcs)
    # all four joints created by the two fillets are smooth
    assert all(joint.smooth for joint in result.joints[:4])
    assert [round(j.kink_deg) for j in (result.joints[4], result.joints[5])] == [90, 90]
    # the trimmed parabola is still reported as a parabola
    parabola_edge = result.edges[2]
    assert parabola_edge.kind == "parabola" and parabola_edge.info["sag"] == 10
    assert parabola_edge.info.get("trimmed") is True
    assert parabola_edge.length == pytest.approx(81.19, abs=0.1)
    assert not result.warnings
    # fillet arc allowance follows corner_allowance / incoming edge allowance
    assert arcs[0].allowance == pytest.approx(10)
    assert arcs[1].allowance == pytest.approx(10)


def test_curve_corner_allowance_can_be_overridden():
    result = (
        Piece("panel")
        .start((0, 0))
        .line_to((100, 0), allowance=0, corner_radius=12, corner_allowance=7)
        .parabola_to((100, 60), sag=8, allowance=5)
        .line_to((0, 60), allowance=0)
        .close(allowance=0)
    ).build()
    arc = next(edge for edge in result.edges if edge.kind == "fillet_arc")
    assert arc.allowance == pytest.approx(7)
    assert arc.info["radius"] == pytest.approx(12)


def test_fillet_solver_returns_tangent_arc_for_curve_pairs():
    cases = [
        (Line((30, 0), (180, 0)), Parabola((180, 0), (180, 110), sag=10), 20),
        (Parabola((180, 0), (180, 110), sag=10), Line((180, 110), (30, 110)), 20),
        (Parabola((180, 0), (180, 110), sag=10), Catenary((180, 110), (30, 150), sag=8), 15),
        (TangentArc.fit((0, 0), (30, 30), (1, 0)), Line((30, 30), (80, 30)), 10),
        (Line((-20, 0), (0, 0)), CircularArc((10, 0), 10, math.pi, -math.pi / 2), 5),
    ]
    for curve_in, curve_out, radius in cases:
        arc, trim_in, trim_out = fit_curve_fillet(curve_in, curve_out, radius)
        assert arc.kind == "fillet_arc" and arc.radius == pytest.approx(radius)
        assert 0.0 <= trim_in <= curve_in.length + 1e-9
        assert 0.0 <= trim_out <= curve_out.length + 1e-9
        point_in, tangent_in = curve_in.locate_by_length(curve_in.length - trim_in)
        point_out, tangent_out = curve_out.locate_by_length(trim_out)
        assert norm(arc.start_point - point_in) < 1e-4
        assert norm(arc.end_point - point_out) < 1e-4
        assert norm(arc.start_tangent() - tangent_in) < 1e-3
        assert norm(arc.end_tangent() - tangent_out) < 1e-3

    with pytest.raises(ValueError, match="cannot fit a fillet of radius"):
        fit_curve_fillet(
            Parabola((180, 0), (180, 110), sag=10), Line((180, 110), (30, 110)), 200
        )


def test_curve_to_curve_corner_parabola_catenary():
    result = (
        Piece("curve_pair")
        .start((0, 0), corner_radius=12, corner_allowance=10)
        .line_to((100, 0), allowance=10, corner_radius=12)
        .parabola_to((100, 80), sag=10, allowance=10, corner_radius=12)
        .catenary_to((0, 80), sag=8, allowance=10, corner_radius=12)
        .close(allowance=10)
    ).build()
    assert result.closed
    arcs = [edge for edge in result.edges if edge.kind == "fillet_arc"]
    assert len(arcs) == 4
    assert all(joint.smooth for joint in result.joints)
    kinds = {edge.kind for edge in result.edges}
    assert {"parabola", "catenary", "fillet_arc", "line"} <= kinds
    assert not any("self-intersects" in warning for warning in result.warnings)


def test_tangent_arc_to_line_corner_is_rounded():
    result = (
        Piece("arch")
        .start((0, 0))
        .line_to((100, 0), allowance=10)
        # this corner is concave (reflex), so the fillet arc allowance must be < R
        .tangent_arc_to((130, 30), allowance=10, corner_radius=10, corner_allowance=4)
        .line_to((180, 30), allowance=10)
        .line_to((0, 0), allowance=10)
    ).build()
    kinds = [edge.kind for edge in result.edges]
    assert "tangent_arc" in kinds and "fillet_arc" in kinds
    fillet = next(edge for edge in result.edges if edge.kind == "fillet_arc")
    assert fillet.allowance == pytest.approx(4) and fillet.info["radius"] == pytest.approx(10)
    arc_index = kinds.index("fillet_arc")
    assert result.joints[arc_index - 1].smooth and result.joints[arc_index].smooth
    # the tangent arc is trimmed before its original end point (130, 30) by the fillet
    tangent_edge = next(edge for edge in result.edges if edge.kind == "tangent_arc")
    assert tangent_edge.info["sweep_deg"] < 90
    assert not np.allclose(tangent_edge.end, (130, 30), atol=1e-3)
    assert tangent_edge.length < 47.12
    assert np.allclose(tangent_edge.end, fillet.start, atol=1e-6)


def test_corner_radius_at_start_next_to_a_curve():
    result = (
        Piece("start_curve")
        .start((0, 0), corner_radius=8, corner_allowance=5)
        .parabola_to((60, 20), sag=5, allowance=5)
        .line_to((60, 50), allowance=5)
        .line_to((0, 50), allowance=5)
        .close(allowance=5)
    ).build()
    kinds = [edge.kind for edge in result.edges]
    assert kinds[-1] == "fillet_arc"
    assert result.joints[-2].smooth and result.joints[-1].smooth


def test_too_large_curve_corner_radius_reports_vertex_and_edges():
    piece = (
        Piece("panel")
        .start((30, 0))
        .line_to((180, 0), allowance=0, corner_radius=300)
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0)
        .close(allowance=0)
    )
    with pytest.raises(ValueError, match="corner_radius at vertex.*line.*parabola"):
        piece.build()


def test_smooth_corner_with_radius_is_ignored_with_warning():
    result = (
        Piece("arch")
        .start((0, 0))
        .line_to((100, 0), allowance=5)
        .tangent_arc_to((130, 30), allowance=5, corner_radius=10)
        .line_to((130, 70), allowance=5)
        .close(allowance=5)
    ).build()
    assert any("is straight" in warning for warning in result.warnings)
    assert all(edge.kind != "fillet_arc" or edge.allowance == 5 for edge in result.edges)


def test_trim_curve_for_every_curve_type():
    line = Line((0, 0), (100, 0))
    assert trim_curve(line, 10, 20).length == pytest.approx(70)
    assert trim_curve(line, 40, 60) is None

    parabola = Parabola((0, 0), (100, 0), sag=10)
    trimmed_parabola = trim_curve(parabola, 5, 5)
    assert isinstance(trimmed_parabola, SampledCurve)
    assert trimmed_parabola.kind == "parabola" and trimmed_parabola.info["sag"] == 10
    assert trimmed_parabola.info["trimmed"] is True
    assert trimmed_parabola.length == pytest.approx(parabola.length - 10, abs=0.02)
    assert np.allclose(trimmed_parabola.start_point, parabola.locate_by_length(5)[0], atol=1e-9)

    catenary = Catenary((0, 0), (100, 0), sag=10)
    trimmed_catenary = trim_curve(catenary, 4, 6)
    assert trimmed_catenary.kind == "catenary" and trimmed_catenary.length == pytest.approx(catenary.length - 10, abs=0.02)

    arc = CircularArc((0, 0), 10, 0, math.pi / 2)
    trimmed_arc = trim_curve(arc, 2, 3)
    assert isinstance(trimmed_arc, CircularArc) and trimmed_arc.length == pytest.approx(arc.length - 5)

    with pytest.raises(ValueError, match="exceed"):
        trim_curve(line, 60, 60)
