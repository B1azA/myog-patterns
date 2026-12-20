"""Curve primitives used as edges of a pattern piece."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .geometry import (
    as_point,
    dot,
    left_normal,
    norm,
    polyline_length,
    rotate,
    sample_arc,
    signed_angle,
    unit,
    wrap_angle,
)


class Curve:
    """Base class for all edge curves (stored as a sampled polyline plus metadata)."""

    kind: str = "curve"
    points: np.ndarray
    length: float
    info: dict[str, Any]

    @property
    def start_point(self) -> np.ndarray:
        return self.points[0]

    @property
    def end_point(self) -> np.ndarray:
        return self.points[-1]

    def start_tangent(self) -> np.ndarray:
        raise NotImplementedError

    def end_tangent(self) -> np.ndarray:
        raise NotImplementedError

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        """Return (point, unit tangent) at arc length `s` from the start (polyline fallback)."""
        pts = np.asarray(self.points, dtype=float)
        segments = np.diff(pts, axis=0)
        seg_len = np.linalg.norm(segments, axis=1)
        total = float(seg_len.sum())
        if total < 1e-12:
            tangent = np.array([1.0, 0.0])
            return pts[0].copy(), tangent
        target = min(max(float(s), 0.0), total)
        cumulative = np.concatenate([[0.0], np.cumsum(seg_len)])
        index = int(np.searchsorted(cumulative, target, side="right") - 1)
        index = min(max(index, 0), len(segments) - 1)
        if seg_len[index] < 1e-15:
            index = int(np.argmax(seg_len > 1e-15))
        local = (target - cumulative[index]) / seg_len[index] if seg_len[index] > 0 else 0.0
        local = min(max(local, 0.0), 1.0)
        point = pts[index] + local * segments[index]
        tangent = segments[index] / seg_len[index]
        return point, tangent


class Line(Curve):
    def __init__(self, p0, p1):
        self.p0 = as_point(p0)
        self.p1 = as_point(p1)
        delta = self.p1 - self.p0
        self.length = norm(delta)
        if self.length < 1e-9:
            raise ValueError("Line endpoints coincide (zero-length edge)")
        self._dir = delta / self.length
        self.points = np.array([self.p0, self.p1])
        self.kind = "line"
        self.info = {}

    def start_tangent(self) -> np.ndarray:
        return self._dir.copy()

    def end_tangent(self) -> np.ndarray:
        return self._dir.copy()

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        target = min(max(float(s), 0.0), self.length)
        return self.p0 + self._dir * target, self._dir.copy()


class Parabola(Curve):
    """Parabolic bulge between two points.

    The curve is P(t) = p0 + t*(p1-p0) + 4*sag*t*(1-t)*n, where n is the unit
    normal pointing to the visual left of the travel direction (which is the
    outward side for a clockwise closed outline). Positive `sag` bulges to the
    left of travel, negative `sag` to the right.
    """

    def __init__(self, p0, p1, sag: float, tol: float = 0.02):
        self.p0 = as_point(p0)
        self.p1 = as_point(p1)
        self.sag = float(sag)
        if not math.isfinite(self.sag):
            raise ValueError("sag must be a finite number")
        v = self.p1 - self.p0
        chord = norm(v)
        if chord < 1e-9:
            raise ValueError("Parabola endpoints coincide")
        u = v / chord
        n_left = left_normal(u)
        self._v = v
        self._n_left = n_left
        if abs(self.sag) < 1e-12:
            steps = 1
        else:
            steps = int(math.ceil(math.sqrt(abs(self.sag) / tol)))
            steps = min(max(steps, 8), 4096)
        t = np.linspace(0.0, 1.0, steps + 1)
        self._t_samples = t
        bump = 4.0 * self.sag * t * (1.0 - t)
        self.points = self.p0[None, :] + t[:, None] * v[None, :] + bump[:, None] * n_left[None, :]
        self.length = polyline_length(self.points)
        self._arc_lengths = np.concatenate(
            [[0.0], np.cumsum(np.linalg.norm(np.diff(self.points, axis=0), axis=1))]
        )
        derivative = v[None, :] + (4.0 * self.sag * (1.0 - 2.0 * t))[:, None] * n_left[None, :]
        self._unit_tangents = derivative / np.linalg.norm(derivative, axis=1)[:, None]
        self._t0 = self._unit_tangents[0].copy()
        self._t1 = self._unit_tangents[-1].copy()
        self.kind = "parabola"
        self.info = {"sag": self.sag}

    def start_tangent(self) -> np.ndarray:
        return self._t0.copy()

    def end_tangent(self) -> np.ndarray:
        return self._t1.copy()

    def unit_tangents(self) -> np.ndarray:
        """Unit travel-direction tangents at every sampled point."""
        return self._unit_tangents.copy()

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        target = min(max(float(s), 0.0), self.length)
        t = float(np.interp(target, self._arc_lengths, self._t_samples))
        point = (
            self.p0
            + t * self._v
            + (4.0 * self.sag * t * (1.0 - t)) * self._n_left
        )
        derivative = self._v + (4.0 * self.sag * (1.0 - 2.0 * t)) * self._n_left
        return point, derivative / norm(derivative)


def _solve_catenary_parameter(chord: float, sag: float) -> float:
    """Find the catenary parameter `a` such that a catenary of chord `chord` has sag `sag`."""
    half = 0.5 * chord

    def offset(a: float) -> float:
        # a * (cosh(half / a) - 1), written with sinh to avoid cancellation for small sags
        ratio = half / (2.0 * a)
        if ratio > 350.0:
            return float("inf")
        return 2.0 * a * math.sinh(ratio) ** 2

    guess = chord * chord / (8.0 * sag)
    if offset(guess) > sag:
        lo = guess
        hi = guess * 2.0
        while offset(hi) > sag:
            hi *= 2.0
            if hi > 1e12:
                break
    else:
        hi = guess
        lo = guess * 0.5
        while offset(lo) < sag:
            lo *= 0.5
            if lo < 1e-12:
                break
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        if offset(mid) > sag:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


class Catenary(Curve):
    """Catenary (hanging chain) bulge between two points with a given sag at the midpoint.

    Same sign convention as Parabola: positive `sag` bulges to the visual left
    of the travel direction, negative `sag` to the right. This is the physically
    accurate curve for tensioned cat-cut tarp edges; `sag` is measured at the
    middle of the chord.
    """

    def __init__(self, p0, p1, sag: float, tol: float = 0.02):
        self.p0 = as_point(p0)
        self.p1 = as_point(p1)
        self.sag = float(sag)
        if not math.isfinite(self.sag):
            raise ValueError("sag must be a finite number")
        v = self.p1 - self.p0
        chord = norm(v)
        if chord < 1e-9:
            raise ValueError("Catenary endpoints coincide")
        u = v / chord
        n_left = left_normal(u)
        magnitude = abs(self.sag)
        direction = 1.0 if self.sag >= 0.0 else -1.0
        self._u = u
        self._n_left = n_left
        self._direction = direction
        self._chord = chord
        if magnitude < 1e-12:
            self.a = math.inf
            steps = 1
            self._end_cosh = 1.0
        else:
            self.a = _solve_catenary_parameter(chord, magnitude)
            steps = min(max(int(math.ceil(math.sqrt(magnitude / tol))), 8), 4096)
            self._end_cosh = math.cosh(0.5 * chord / self.a)
        x = np.linspace(-0.5 * chord, 0.5 * chord, steps + 1)
        self._x_samples = x
        if magnitude < 1e-12:
            bump = np.zeros_like(x)
            slope = np.zeros_like(x)
        else:
            bump = direction * self.a * (self._end_cosh - np.cosh(x / self.a))
            slope = -direction * np.sinh(x / self.a)
        midpoint = 0.5 * (self.p0 + self.p1)
        self._midpoint = midpoint
        self.points = (
            midpoint[None, :] + x[:, None] * u[None, :] + bump[:, None] * n_left[None, :]
        )
        self.points[0] = self.p0
        self.points[-1] = self.p1
        self.length = polyline_length(self.points)
        self._arc_lengths = np.concatenate(
            [[0.0], np.cumsum(np.linalg.norm(np.diff(self.points, axis=0), axis=1))]
        )
        derivative = u[None, :] + slope[:, None] * n_left[None, :]
        self._unit_tangents = derivative / np.linalg.norm(derivative, axis=1)[:, None]
        self._t0 = self._unit_tangents[0].copy()
        self._t1 = self._unit_tangents[-1].copy()
        self.kind = "catenary"
        self.info = {"sag": self.sag, "a": self.a}

    def start_tangent(self) -> np.ndarray:
        return self._t0.copy()

    def end_tangent(self) -> np.ndarray:
        return self._t1.copy()

    def unit_tangents(self) -> np.ndarray:
        """Unit travel-direction tangents at every sampled point."""
        return self._unit_tangents.copy()

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        target = min(max(float(s), 0.0), self.length)
        x = float(np.interp(target, self._arc_lengths, self._x_samples))
        if abs(self.sag) < 1e-12:
            bump = 0.0
            slope = 0.0
        else:
            bump = self._direction * self.a * (self._end_cosh - math.cosh(x / self.a))
            slope = -self._direction * math.sinh(x / self.a)
        point = self._midpoint + x * self._u + bump * self._n_left
        derivative = self._u + slope * self._n_left
        return point, derivative / norm(derivative)


class CircularArc(Curve):
    """Circular arc: angles are measured in the SVG coordinate system.

    Points are center + radius * (cos(a), sin(a)) for a from start_angle to
    start_angle + sweep. A positive `sweep` means the polar angle increases
    (visually clockwise in y-down SVG coordinates).
    """

    def __init__(
        self,
        center,
        radius: float,
        start_angle: float,
        sweep: float,
        tol: float = 0.02,
        *,
        kind: str = "arc",
        info: dict[str, Any] | None = None,
    ):
        self.center = as_point(center)
        self.radius = float(radius)
        self.start_angle = float(start_angle)
        self.sweep = float(sweep)
        if not math.isfinite(self.radius) or self.radius <= 0.0:
            raise ValueError("Arc radius must be a positive number")
        if not math.isfinite(self.sweep) or abs(self.sweep) < 1e-12:
            raise ValueError("Arc sweep must be non-zero")
        self.points = sample_arc(self.center, self.radius, self.start_angle, self.sweep, tol)
        self.length = self.radius * abs(self.sweep)
        self.kind = kind
        self.info = {
            "radius": self.radius,
            "sweep_deg": math.degrees(self.sweep),
            "center": (float(self.center[0]), float(self.center[1])),
        }
        if info:
            self.info.update(info)

    def _direction_sign(self) -> float:
        return 1.0 if self.sweep > 0.0 else -1.0

    def start_tangent(self) -> np.ndarray:
        a = self.start_angle
        return np.array([-math.sin(a), math.cos(a)]) * self._direction_sign()

    def end_tangent(self) -> np.ndarray:
        a = self.start_angle + self.sweep
        return np.array([-math.sin(a), math.cos(a)]) * self._direction_sign()

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        target = min(max(float(s), 0.0), self.length)
        sign = self._direction_sign()
        angle = self.start_angle + sign * target / self.radius
        point = self.center + self.radius * np.array([math.cos(angle), math.sin(angle)])
        tangent = np.array([-math.sin(angle), math.cos(angle)]) * sign
        return point, tangent


class TangentArc(CircularArc):
    """Single circular arc tangent to the previous edge at its start point."""

    @classmethod
    def fit(cls, p0, p1, start_tangent, tol: float = 0.02) -> "TangentArc":
        p0 = as_point(p0)
        p1 = as_point(p1)
        t0 = unit(np.asarray(start_tangent, dtype=float), "start tangent")
        d = p1 - p0
        chord = norm(d)
        if chord < 1e-9:
            raise ValueError("Target point coincides with the arc start point")
        n0 = left_normal(t0)
        denom = 2.0 * dot(d, n0)
        if abs(denom) < 1e-9 * chord:
            raise ValueError(
                "cannot fit a circular arc tangent to the previous edge: the target point "
                "lies on the start tangent line; use line_to() or biarc_to()"
            )
        rho = chord * chord / denom
        center = p0 + rho * n0
        radius = abs(rho)
        a0 = math.atan2(p0[1] - center[1], p0[0] - center[0])
        a1 = math.atan2(p1[1] - center[1], p1[0] - center[0])
        t_inc = np.array([-math.sin(a0), math.cos(a0)])
        two_pi = 2.0 * math.pi
        if dot(t0, t_inc) >= 0.0:
            sweep = (a1 - a0) % two_pi
        else:
            sweep = -((a0 - a1) % two_pi)
        if abs(sweep) < 1e-9:
            raise ValueError("Tangent arc has zero sweep")
        return cls(center, radius, a0, sweep, tol, kind="tangent_arc")


def _biarc_segment(p0, p1, start_tangent, turn: float, tol: float) -> Curve:
    """Build one biarc segment from `p0` to `p1` with the given start tangent.

    `turn` is the planned tangent rotation; it only decides whether the segment
    degenerates to a straight line. The actual circular arc is fitted directly
    from the endpoints and the start tangent, which keeps it geometrically
    consistent even when the planned rotation exceeds a full circle.
    """
    if abs(turn) < 1e-9:
        return Line(p0, p1)
    if abs(math.sin(0.5 * turn)) < 1e-9:
        raise ValueError(
            "Biarc construction hit a degenerate full-circle segment; adjust the split or the adjacent edges"
        )
    arc = TangentArc.fit(p0, p1, start_tangent, tol)
    arc.kind = "biarc_arc"
    return arc


class Biarc(Curve):
    """Two G1-continuous circular arcs joining two points with given end tangents.

    The start tangent continues the previous edge and the end tangent leads
    into the following edge, so the connection is smooth at both ends even
    when no single circle can do it. `split` in (0, 1) shifts the joint
    between the two arcs (0.5 = equal chord lengths).
    """

    kind = "biarc"

    def __init__(self, first: Curve, second: Curve, split: float):
        self.components = [first, second]
        self.split = float(split)
        chunks = [first.points] + [c.points[1:] for c in self.components[1:]]
        self.points = np.vstack(chunks)
        self.length = float(sum(c.length for c in self.components))
        radii = tuple(float(c.radius) if isinstance(c, CircularArc) else None for c in self.components)
        sweeps = tuple(math.degrees(c.sweep) if isinstance(c, CircularArc) else 0.0 for c in self.components)
        self.info = {"split": self.split, "radii": radii, "sweeps_deg": sweeps}

    @classmethod
    def fit(cls, p0, p1, start_tangent, end_tangent, split: float = 0.5, tol: float = 0.02) -> Curve:
        p0 = as_point(p0)
        p1 = as_point(p1)
        t0 = unit(np.asarray(start_tangent, dtype=float), "start tangent")
        t1 = unit(np.asarray(end_tangent, dtype=float), "end tangent")
        split = float(split)
        if not (0.0 < split < 1.0):
            raise ValueError("split must be strictly between 0 and 1")
        d = p1 - p0
        dist = norm(d)
        if dist < 1e-9:
            raise ValueError("Biarc endpoints coincide")
        delta = signed_angle(t0, t1)
        beta = signed_angle(t0, d)
        if abs(delta) < 1e-7:
            # Equal tangents: S-shaped biarc (or a plain straight segment).
            if abs(math.sin(beta)) < 1e-7:
                if math.cos(beta) > 0.0:
                    return Line(p0, p1)
                raise ValueError(
                    "cannot build a biarc: the target lies on the tangent line behind the start point"
                )
            length0 = (1.0 - split) * dist
            length1 = split * dist
            alpha = beta
            phi0 = 2.0 * beta
            phi1 = -2.0 * beta
        else:
            half = 0.5 * delta
            sin_half = math.sin(half)
            gamma = split * half
            length0 = dist * math.sin(half - gamma) / sin_half
            length1 = dist * math.sin(gamma) / sin_half
            alpha = beta - gamma
            phi0 = 2.0 * alpha
            phi1 = delta - phi0
        if length0 <= 1e-12 or length1 <= 1e-12:
            raise ValueError("Biarc construction produced a zero-length arc; adjust split")
        joint = p0 + length0 * rotate(t0, alpha)
        joint_tangent = rotate(t0, phi0)
        first = _biarc_segment(p0, joint, t0, phi0, tol)
        second = _biarc_segment(joint, p1, joint_tangent, phi1, tol)
        tangent_error = norm(second.end_tangent() - t1)
        if tangent_error > 1e-6:
            raise ValueError(
                f"Biarc construction failed to match the end tangent (error {tangent_error:.3g}); "
                "adjust the split or the adjacent edges"
            )
        return cls(first, second, split)

    def start_tangent(self) -> np.ndarray:
        return self.components[0].start_tangent()

    def end_tangent(self) -> np.ndarray:
        return self.components[-1].end_tangent()

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        target = min(max(float(s), 0.0), self.length)
        first = self.components[0]
        if target <= first.length:
            return first.locate_by_length(target)
        return self.components[1].locate_by_length(target - first.length)


class SampledCurve(Curve):
    """Generic sampled curve with stored unit tangents (used for trimmed curves)."""

    def __init__(self, points, tangents, kind: str, info: dict[str, Any] | None = None):
        pts = np.asarray(points, dtype=float)
        tans = np.asarray(tangents, dtype=float)
        if pts.ndim != 2 or pts.shape[1] != 2 or len(pts) < 2:
            raise ValueError("SampledCurve needs at least two 2D points")
        if tans.shape != pts.shape:
            raise ValueError("SampledCurve tangents must match the points shape")
        lengths = np.linalg.norm(tans, axis=1)
        if np.any(lengths < 1e-12):
            raise ValueError("SampledCurve tangents must be non-zero vectors")
        self.points = pts
        self._unit_tangents = tans / lengths[:, None]
        self._arc_lengths = np.concatenate(
            [[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        )
        self.length = float(self._arc_lengths[-1])
        if self.length < 1e-9:
            raise ValueError("SampledCurve has zero length")
        self.kind = kind
        self.info = dict(info or {})
        self.info["trimmed"] = True

    def start_tangent(self) -> np.ndarray:
        return self._unit_tangents[0].copy()

    def end_tangent(self) -> np.ndarray:
        return self._unit_tangents[-1].copy()

    def unit_tangents(self) -> np.ndarray:
        return self._unit_tangents.copy()

    def locate_by_length(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        target = min(max(float(s), 0.0), self.length)
        pts = self.points
        cumulative = self._arc_lengths
        index = int(np.searchsorted(cumulative, target, side="right") - 1)
        index = min(max(index, 0), len(pts) - 2)
        span = cumulative[index + 1] - cumulative[index]
        local = (target - cumulative[index]) / span if span > 0 else 0.0
        local = min(max(local, 0.0), 1.0)
        point = pts[index] + local * (pts[index + 1] - pts[index])
        tangent = (1.0 - local) * self._unit_tangents[index] + local * self._unit_tangents[index + 1]
        return point, tangent / norm(tangent)


def _sample_unit_tangent(curve: Curve, index: int) -> np.ndarray:
    tangents = getattr(curve, "_unit_tangents", None)
    if tangents is not None and index < len(tangents):
        return np.asarray(tangents[index], dtype=float)
    point, tangent = curve.locate_by_length(float(curve._arc_lengths[index]) if hasattr(curve, "_arc_lengths") else 0.0)
    return tangent


def _trim_sampled_curve(curve: Curve, start_trim: float, end_trim: float) -> Curve:
    """Trim a sampled curve (parabola, catenary, sampled curve) into a SampledCurve."""
    length = curve.length
    if start_trim <= 1e-12 and end_trim <= 1e-12:
        return curve
    p_start, t_start = curve.locate_by_length(start_trim)
    p_end, t_end = curve.locate_by_length(length - end_trim)
    pts = [p_start]
    tans = [t_start]
    cumulative = np.concatenate(
        [[0.0], np.cumsum(np.linalg.norm(np.diff(curve.points, axis=0), axis=1))]
    )
    for index in range(1, len(curve.points) - 1):
        position = float(cumulative[index])
        if position > start_trim + 1e-9 and position < length - end_trim - 1e-9:
            pts.append(curve.points[index])
            tans.append(_sample_unit_tangent(curve, index))
    pts.append(p_end)
    tans.append(t_end)
    return SampledCurve(np.array(pts, dtype=float), np.array(tans, dtype=float), curve.kind, curve.info)


def trim_curve(curve: Curve, start_trim: float, end_trim: float, tol: float = 0.02) -> Curve | None:
    """Return `curve` with `start_trim` / `end_trim` millimetres removed from its ends.

    Returns None when the curve is (almost) completely consumed.
    """
    start_trim = float(start_trim)
    end_trim = float(end_trim)
    if start_trim < -1e-9 or end_trim < -1e-9:
        raise ValueError("Trim lengths must be non-negative")
    start_trim = max(start_trim, 0.0)
    end_trim = max(end_trim, 0.0)
    if start_trim + end_trim > curve.length + 1e-7:
        raise ValueError("Trim lengths exceed the curve length")
    if curve.length - start_trim - end_trim <= 1e-7:
        return None
    if start_trim <= 1e-12 and end_trim <= 1e-12:
        return curve
    if isinstance(curve, Line):
        return Line(curve.p0 + curve._dir * start_trim, curve.p1 - curve._dir * end_trim)
    if isinstance(curve, CircularArc):
        sign = curve._direction_sign()
        new_start = curve.start_angle + sign * start_trim / curve.radius
        new_sweep = curve.sweep - sign * (start_trim + end_trim) / curve.radius
        if abs(new_sweep) < 1e-12:
            return None
        info = dict(curve.info)
        info["sweep_deg"] = math.degrees(new_sweep)
        return CircularArc(curve.center, curve.radius, new_start, new_sweep, tol, kind=curve.kind, info=info)
    if isinstance(curve, Biarc):
        remaining_start = start_trim
        components: list[Curve] = []
        for component in curve.components:
            if remaining_start <= 1e-12:
                components.append(component)
                continue
            if remaining_start >= component.length - 1e-9:
                remaining_start -= component.length
                continue
            trimmed = trim_curve(component, remaining_start, 0.0, tol)
            remaining_start = 0.0
            if trimmed is not None:
                components.append(trimmed)
        remaining_end = end_trim
        kept: list[Curve] = []
        for component in reversed(components):
            if remaining_end <= 1e-12:
                kept.append(component)
                continue
            if remaining_end >= component.length - 1e-9:
                remaining_end -= component.length
                continue
            trimmed = trim_curve(component, 0.0, remaining_end, tol)
            remaining_end = 0.0
            if trimmed is not None:
                kept.append(trimmed)
        kept.reverse()
        if not kept:
            return None
        if len(kept) == 1:
            return kept[0]
        if len(kept) == 2:
            return Biarc(kept[0], kept[1], curve.split)
        return _trim_sampled_curve(curve, start_trim, end_trim)
    return _trim_sampled_curve(curve, start_trim, end_trim)
