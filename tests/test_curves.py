"""Tests for the low-level curve primitives."""

import math

import numpy as np
import pytest

from myog_patterns import Biarc, Catenary, CircularArc, Line, Parabola, TangentArc, as_point
from myog_patterns.geometry import norm


def test_as_point_validation():
    assert np.allclose(as_point((1, 2)), (1, 2))
    with pytest.raises(ValueError, match="Expected a point"):
        as_point((1, 2, 3))
    with pytest.raises(ValueError, match="finite"):
        as_point((float("nan"), 0))


def test_line():
    line = Line((0, 0), (10, 0))
    assert line.kind == "line"
    assert line.length == pytest.approx(10)
    assert np.allclose(line.start_point, (0, 0)) and np.allclose(line.end_point, (10, 0))
    assert np.allclose(line.start_tangent(), (1, 0)) and np.allclose(line.end_tangent(), (1, 0))
    with pytest.raises(ValueError, match="coincide"):
        Line((0, 0), (0, 0))


def test_parabola_bulge_side_and_endpoints():
    right = Parabola((0, 0), (100, 0), sag=10)
    assert right.kind == "parabola" and right.info["sag"] == 10
    # positive sag bulges to the visual left of travel (+x travel -> up in SVG = negative y)
    assert right.points[:, 1].min() == pytest.approx(-10, abs=0.03)
    assert right.points[:, 1].max() == pytest.approx(0, abs=1e-9)
    assert np.allclose(right.start_point, (0, 0)) and np.allclose(right.end_point, (100, 0))
    assert right.length > 100

    left = Parabola((0, 0), (100, 0), sag=-10)
    assert left.points[:, 1].max() == pytest.approx(10, abs=0.03)

    flat = Parabola((0, 0), (100, 0), sag=0)
    assert flat.length == pytest.approx(100) and np.allclose(flat.points[:, 1], 0)
    with pytest.raises(ValueError, match="sag"):
        Parabola((0, 0), (100, 0), sag=float("inf"))
    with pytest.raises(ValueError, match="coincide"):
        Parabola((0, 0), (0, 0), sag=5)


@pytest.mark.parametrize("sag", [0.0, 1.0, 10.0, 50.0, -12.0])
def test_catenary_endpoints_sag_and_parameter(sag):
    chord = 100.0
    curve = Catenary((0, 0), (chord, 0), sag=sag, tol=0.005)
    assert curve.kind == "catenary" and curve.info["sag"] == sag
    assert np.allclose(curve.start_point, (0, 0)) and np.allclose(curve.end_point, (chord, 0))
    if abs(sag) < 1e-12:
        assert curve.length == pytest.approx(chord)
        assert curve.points[:, 1].max() == pytest.approx(0)
        assert np.allclose(curve.start_tangent(), (1, 0))
        return
    if sag > 0:
        assert curve.points[:, 1].min() == pytest.approx(-abs(sag), abs=0.05)
    else:
        assert curve.points[:, 1].max() == pytest.approx(abs(sag), abs=0.05)
    assert curve.length > chord
    a = curve.info["a"]
    assert a * (math.cosh(0.5 * chord / a) - 1.0) == pytest.approx(abs(sag), rel=1e-9)
    # symmetric shape
    assert np.allclose(curve.points[:, 1], curve.points[::-1, 1], atol=1e-9)


def test_catenary_invalid():
    with pytest.raises(ValueError, match="sag"):
        Catenary((0, 0), (10, 0), sag=float("nan"))
    with pytest.raises(ValueError, match="coincide"):
        Catenary((0, 0), (0, 0), sag=3)


def test_tangent_arc_fit():
    arc = TangentArc.fit((0, 0), (30, 30), (1, 0))
    assert arc.kind == "tangent_arc"
    assert arc.radius == pytest.approx(30)
    assert np.allclose(arc.center, (0, 30))
    assert arc.info["sweep_deg"] == pytest.approx(90)
    assert np.allclose(arc.end_point, (30, 30))
    assert np.allclose(arc.start_tangent(), (1, 0))
    assert np.allclose(arc.end_tangent(), (0, 1))
    with pytest.raises(ValueError, match="lies on the start tangent line"):
        TangentArc.fit((0, 0), (10, 0), (1, 0))
    with pytest.raises(ValueError, match="coincide"):
        TangentArc.fit((0, 0), (0, 0), (1, 0))


def test_tangent_arc_random_matches_endpoint_and_start_tangent():
    rng = np.random.default_rng(123)
    for _ in range(80):
        p0 = rng.uniform(-40, 40, 2)
        p1 = rng.uniform(-40, 40, 2)
        if norm(p1 - p0) < 4:
            continue
        angle = rng.uniform(-math.pi, math.pi)
        tangent = np.array([math.cos(angle), math.sin(angle)])
        try:
            arc = TangentArc.fit(p0, p1, tangent)
        except ValueError:
            continue
        assert np.allclose(arc.start_point, p0, atol=1e-9)
        assert norm(arc.end_point - p1) < 1e-7
        assert norm(arc.start_tangent() - tangent) < 1e-7


def test_circular_arc():
    arc = CircularArc((0, 0), 10, 0, math.pi / 2)
    assert arc.kind == "arc"
    assert arc.length == pytest.approx(5 * math.pi)
    assert np.allclose(arc.start_point, (10, 0))
    assert np.allclose(arc.end_point, (0, 10))
    assert np.allclose(arc.start_tangent(), (0, 1)) and np.allclose(arc.end_tangent(), (-1, 0))
    assert arc.info["radius"] == pytest.approx(10)
    assert arc.info["center"] == pytest.approx((0, 0))
    with pytest.raises(ValueError, match="radius"):
        CircularArc((0, 0), 0, 0, 1)
    with pytest.raises(ValueError, match="sweep"):
        CircularArc((0, 0), 5, 0, 0)


def test_biarc_smooth_random_cases():
    rng = np.random.default_rng(7)
    for _ in range(150):
        p0 = rng.uniform(-40, 40, 2)
        p1 = rng.uniform(-40, 40, 2)
        if norm(p1 - p0) < 4:
            continue
        a0, a1 = rng.uniform(-math.pi, math.pi, 2)
        t0 = np.array([math.cos(a0), math.sin(a0)])
        t1 = np.array([math.cos(a1), math.sin(a1)])
        curve = Biarc.fit(p0, p1, t0, t1, split=rng.uniform(0.1, 0.9))
        if not isinstance(curve, Biarc):
            continue
        first, second = curve.components
        assert curve.kind == "biarc"
        assert np.allclose(curve.start_point, p0, atol=1e-9)
        assert norm(curve.end_point - p1) < 1e-6
        assert norm(first.end_point - second.start_point) < 1e-6
        assert norm(first.end_tangent() - second.start_tangent()) < 1e-6
        assert norm(curve.start_tangent() - t0) < 1e-6
        assert norm(curve.end_tangent() - t1) < 1e-6
        assert len(curve.info["radii"]) == 2 and len(curve.info["sweeps_deg"]) == 2


def test_biarc_split_and_degenerate_cases():
    a = Biarc.fit((0, 0), (40, 20), (1, 0), (1, 0), split=0.25)
    b = Biarc.fit((0, 0), (40, 20), (1, 0), (1, 0), split=0.75)
    assert isinstance(a, Biarc) and isinstance(b, Biarc)
    assert a.info["radii"] != b.info["radii"]
    for curve in (a, b):
        assert np.allclose(curve.end_point, (40, 20), atol=1e-7)
        assert np.allclose(curve.start_tangent(), (1, 0)) and np.allclose(curve.end_tangent(), (1, 0))

    # straight degenerate biarc
    straight = Biarc.fit((0, 0), (40, 0), (1, 0), (1, 0))
    assert isinstance(straight, Line) and straight.length == pytest.approx(40)

    with pytest.raises(ValueError, match="split"):
        Biarc.fit((0, 0), (40, 20), (1, 0), (1, 0), split=0.0)
    with pytest.raises(ValueError, match="coincide"):
        Biarc.fit((0, 0), (0, 0), (1, 0), (0, 1))
    with pytest.raises(ValueError, match="behind the start point"):
        Biarc.fit((0, 0), (-40, 0), (1, 0), (1, 0))


def test_biarc_s_curve_when_tangents_parallel():
    curve = Biarc.fit((0, 0), (40, 20), (1, 0), (1, 0), split=0.5)
    assert isinstance(curve, Biarc)
    assert curve.info["sweeps_deg"][0] == pytest.approx(-curve.info["sweeps_deg"][1])
    assert np.allclose(curve.end_point, (40, 20), atol=1e-7)
