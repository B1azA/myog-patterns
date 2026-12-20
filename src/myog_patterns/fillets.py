"""Numerical tangent-arc fillets between arbitrary curve edges."""

from __future__ import annotations

import math

import numpy as np

from .curves import CircularArc, Curve
from .geometry import cross, dot, left_normal, norm, wrap_angle


def _center_incoming(curve: Curve, s_back: float, radius: float, side_sign: float):
    s = curve.length - s_back
    point, tangent = curve.locate_by_length(s)
    return point + left_normal(tangent) * (side_sign * radius), point, tangent


def _center_outgoing(curve: Curve, s_forward: float, radius: float, side_sign: float):
    point, tangent = curve.locate_by_length(s_forward)
    return point + left_normal(tangent) * (side_sign * radius), point, tangent


def fit_curve_fillet(
    curve_in: Curve, curve_out: Curve, radius: float, tol: float = 0.02
) -> tuple[CircularArc, float, float]:
    """Find a circular arc of `radius` tangent to two consecutive curves at their shared corner.

    `curve_in` ends at the corner, `curve_out` starts at the corner.
    Returns `(arc, trim_in, trim_out)`: the fillet arc, the millimetres to trim
    from the end of `curve_in` and from the start of `curve_out`.
    Raises ValueError when no fillet of that radius fits on both curves.
    """
    radius = float(radius)
    u1 = curve_in.end_tangent()
    u2 = curve_out.start_tangent()
    sigma = -1.0 if cross(u1, u2) > 0.0 else 1.0
    l1, l2 = curve_in.length, curve_out.length
    theta = math.acos(max(-1.0, min(1.0, dot(-u1, u2))))
    tangent_estimate = radius / max(math.tan(0.5 * theta), 1e-6)

    def residual(s1: float, s2: float) -> np.ndarray:
        o1, _, _ = _center_incoming(curve_in, min(max(s1, 0.0), l1), radius, sigma)
        o2, _, _ = _center_outgoing(curve_out, min(max(s2, 0.0), l2), radius, sigma)
        return o1 - o2

    def solve(start1: float, start2: float) -> tuple[float, float, float]:
        s1 = min(max(start1, 0.0), l1)
        s2 = min(max(start2, 0.0), l2)
        h1 = max(1e-4, 1e-6 * max(l1, 1.0))
        h2 = max(1e-4, 1e-6 * max(l2, 1.0))
        for _ in range(80):
            r = residual(s1, s2)
            err = norm(r)
            if err < 1e-9:
                return s1, s2, err
            s1_lo, s1_hi = max(s1 - h1, 0.0), min(s1 + h1, l1)
            s2_lo, s2_hi = max(s2 - h2, 0.0), min(s2 + h2, l2)
            d1 = (residual(s1_hi, s2) - residual(s1_lo, s2)) / max(s1_hi - s1_lo, 1e-12)
            d2 = (residual(s1, s2_hi) - residual(s1, s2_lo)) / max(s2_hi - s2_lo, 1e-12)
            jacobian = np.column_stack([d1, d2])
            step, *_ = np.linalg.lstsq(jacobian, -r, rcond=None)
            if not np.all(np.isfinite(step)) or norm(step) < 1e-12:
                break
            improved = False
            alpha = 1.0
            for _ in range(14):
                c1 = min(max(s1 + alpha * step[0], 0.0), l1)
                c2 = min(max(s2 + alpha * step[1], 0.0), l2)
                c_err = norm(residual(c1, c2))
                if c_err < err - 1e-12:
                    s1, s2 = c1, c2
                    improved = True
                    break
                alpha *= 0.5
            if not improved:
                break
        return s1, s2, norm(residual(s1, s2))

    starts: list[tuple[float, float]] = []
    for scale in (1.0, 0.5, 0.25, 0.1, 0.02):
        t = tangent_estimate * scale
        starts.append((min(t, l1), min(t, l2)))
    starts.extend([(0.5 * l1, 0.5 * l2), (0.95 * l1, 0.95 * l2), (0.05 * l1, 0.05 * l2)])

    best: tuple[float, float, float] | None = None
    for start1, start2 in starts:
        candidate = solve(start1, start2)
        if best is None or candidate[2] < best[2]:
            best = candidate
        if candidate[2] < 1e-7:
            break
    if best is None or best[2] > 1e-4:
        raise ValueError(
            f"cannot fit a fillet of radius {radius:g} mm between these curves; reduce the corner radius"
        )
    s1, s2, _ = best
    center1, t1, tan1 = _center_incoming(curve_in, s1, radius, sigma)
    center2, t2, tan2 = _center_outgoing(curve_out, s2, radius, sigma)
    center = 0.5 * (center1 + center2)
    a1 = math.atan2(t1[1] - center[1], t1[0] - center[0])
    a2 = math.atan2(t2[1] - center[1], t2[0] - center[0])
    sweep = wrap_angle(a2 - a1)
    if abs(sweep) < 1e-9:
        raise ValueError("fillet arc has zero sweep")
    arc = CircularArc(center, radius, a1, sweep, tol, kind="fillet_arc")
    if norm(arc.start_tangent() - tan1) > 1e-3 or norm(arc.end_tangent() - tan2) > 1e-3:
        raise ValueError("cannot fit a stable fillet between these curves; try a different radius")
    return arc, s1, s2
