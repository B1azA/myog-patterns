"""Seam-allowance offsetting of pattern edges and joining at corners."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .curves import Biarc, CircularArc, Curve, Line, Parabola
from .geometry import (
    cross,
    dot,
    left_normal,
    norm,
    sample_arc,
    signed_area,
    unit,
    wrap_angle,
)


@dataclass
class OffsetCurve:
    points: np.ndarray
    start_tangent: np.ndarray
    end_tangent: np.ndarray
    length: float


def offset_curve(curve: Curve, allowance: float, side_sign: float, tol: float) -> OffsetCurve:
    """Offset a single edge by `allowance` along side_sign * left_normal(travel)."""
    a = float(allowance)
    if isinstance(curve, Line):
        normal = left_normal(curve._dir) * side_sign
        pts = np.array([curve.p0 + normal * a, curve.p1 + normal * a])
        return OffsetCurve(pts, curve._dir.copy(), curve._dir.copy(), curve.length)
    if isinstance(curve, Biarc):
        parts = [offset_curve(c, a, side_sign, tol) for c in curve.components]
        chunks = [parts[0].points] + [p.points[1:] for p in parts[1:]]
        return OffsetCurve(
            np.vstack(chunks),
            parts[0].start_tangent,
            parts[-1].end_tangent,
            float(sum(p.length for p in parts)),
        )
    if isinstance(curve, CircularArc):
        if a <= 1e-12:
            return OffsetCurve(curve.points.copy(), curve.start_tangent(), curve.end_tangent(), curve.length)
        radial = unit(curve.start_point - curve.center, "arc radius")
        n_out = left_normal(curve.start_tangent()) * side_sign
        sigma = 1.0 if dot(n_out, radial) >= 0.0 else -1.0
        new_radius = curve.radius + sigma * a
        if new_radius <= 1e-9:
            raise ValueError(
                f"seam allowance {a:g} mm is too large for an arc with radius {curve.radius:g} mm "
                "(the cut line would collapse through the arc centre)"
            )
        pts = sample_arc(curve.center, new_radius, curve.start_angle, curve.sweep, tol)
        return OffsetCurve(pts, curve.start_tangent(), curve.end_tangent(), new_radius * abs(curve.sweep))
    if isinstance(curve, Parabola):
        if a <= 1e-12:
            return OffsetCurve(curve.points.copy(), curve.start_tangent(), curve.end_tangent(), curve.length)
        n = len(curve.points) - 1
        t = np.linspace(0.0, 1.0, n + 1)
        v = curve.p1 - curve.p0
        chord = norm(v)
        u = v / chord
        n_left = left_normal(u)
        deriv = v[None, :] + (4.0 * curve.sag * (1.0 - 2.0 * t))[:, None] * n_left[None, :]
        deriv_len = np.linalg.norm(deriv, axis=1)
        tangent = deriv / deriv_len[:, None]
        normals = np.column_stack([tangent[:, 1], -tangent[:, 0]]) * side_sign
        pts = curve.points + normals * a
        length = float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))
        return OffsetCurve(pts, curve.start_tangent(), curve.end_tangent(), length)
    raise TypeError(f"Unsupported curve type: {type(curve).__name__}")


def build_cut_polyline(
    edges: list[Curve],
    allowances: list[float],
    stitch: np.ndarray,
    closed: bool,
    *,
    side: str = "left",
    join_style: str = "miter",
    miter_limit: float = 4.0,
    tolerance: float = 0.02,
) -> tuple[np.ndarray, list[str]]:
    """Offset every edge by its own allowance and join the results at vertices.

    Join rules:
      * smooth joint (tangent continuous): offsets are merged; differing
        allowances produce a straight step between the two offset ends,
      * sharp corner with equal allowances: miter (default, limited by
        miter_limit) or round; bevel when the limit is exceeded,
      * sharp corner with differing allowances: bevel (straight step).
    """
    warnings: list[str] = []
    if closed:
        side_sign = 1.0 if signed_area(stitch) > 0.0 else -1.0
    else:
        side_sign = 1.0 if side == "left" else -1.0

    offs = [offset_curve(curve, allow, side_sign, tolerance) for curve, allow in zip(edges, allowances)]
    pts = [o.points.astype(float).copy() for o in offs]
    extras: dict[tuple[int, int], np.ndarray] = {}
    m = len(offs)

    def join_at(i: int, j: int) -> None:
        allow_i = float(allowances[i])
        allow_j = float(allowances[j])
        tangent_a = offs[i].end_tangent
        tangent_b = offs[j].start_tangent
        point_a = pts[i][-1]
        point_b = pts[j][0]
        sin_turn = cross(tangent_a, tangent_b)
        cos_turn = dot(tangent_a, tangent_b)
        turn = math.atan2(abs(sin_turn), cos_turn)
        if turn < 1e-4:
            # Smooth continuation: merge identical ends; a gap (allowance step) stays as a straight connector.
            if norm(point_b - point_a) < 1e-7:
                pts[j][0] = point_a
            return
        if norm(point_b - point_a) < 1e-9 and abs(allow_i - allow_j) < 1e-9:
            return
        same_allowance = abs(allow_i - allow_j) <= 1e-9
        if same_allowance and join_style in ("miter", "round") and max(allow_i, allow_j) > 1e-9:
            if join_style == "round" and side_sign * sin_turn > 1e-9:
                corner = edges[i].end_point
                va = point_a - corner
                vb = point_b - corner
                if abs(norm(va) - allow_i) < 1e-6 and abs(norm(vb) - allow_j) < 1e-6:
                    ang_a = math.atan2(va[1], va[0])
                    ang_b = math.atan2(vb[1], vb[0])
                    delta = wrap_angle(ang_b - ang_a)
                    if abs(delta) > 1e-9:
                        step = math.sqrt(8.0 * tolerance / max(allow_i, 1e-6))
                        count = max(2, int(math.ceil(abs(delta) / max(step, 1e-6))))
                        angs = ang_a + np.linspace(0.0, delta, count + 1)
                        arc_pts = corner[None, :] + allow_i * np.column_stack([np.cos(angs), np.sin(angs)])
                        extras[(i, j)] = arc_pts[1:-1]
                        return
            denom = cross(tangent_a, tangent_b)
            if abs(denom) > 1e-9:
                s = cross(point_b - point_a, tangent_b) / denom
                x = point_a + s * tangent_a
                limit = miter_limit * max(allow_i, allow_j)
                if norm(x - point_a) <= limit + 1e-9 and norm(x - point_b) <= limit + 1e-9:
                    pts[i][-1] = x
                    pts[j][0] = x
                    return
        # Default: bevel / straight step between the two offset ends.

    if closed:
        for i in range(m):
            join_at(i, (i + 1) % m)
    else:
        for i in range(m - 1):
            join_at(i, i + 1)

    out: list[np.ndarray] = []
    for i in range(m):
        for p in pts[i]:
            if not out or norm(p - out[-1]) > 1e-9:
                out.append(p)
        j = (i + 1) % m if closed else i + 1
        if (i, j) in extras:
            for p in extras[(i, j)]:
                if not out or norm(p - out[-1]) > 1e-9:
                    out.append(p)
    if closed:
        if len(out) > 1 and norm(out[-1] - out[0]) < 1e-7:
            out.pop()
        if len(out) < 3:
            raise ValueError("cut line collapsed to fewer than 3 points; check the seam allowances")
    else:
        if len(out) < 2:
            raise ValueError("cut line collapsed to fewer than 2 points; check the seam allowances")
    return np.array(out, dtype=float), warnings
