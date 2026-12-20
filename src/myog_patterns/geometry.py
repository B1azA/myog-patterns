"""Low-level 2D geometry helpers (units: mm, SVG coordinates with y pointing down)."""

from __future__ import annotations

import math

import numpy as np

Point = np.ndarray
EPS = 1e-9


def as_point(value) -> Point:
    """Validate and convert a value to a 2D float point."""
    arr = np.asarray(value, dtype=float)
    if arr.shape != (2,):
        raise ValueError(f"Expected a point as (x, y), got {value!r}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"Point coordinates must be finite, got {value!r}")
    return arr


def cross(a, b) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def dot(a, b) -> float:
    return float(a[0] * b[0] + a[1] * b[1])


def norm(v) -> float:
    return math.hypot(float(v[0]), float(v[1]))


def unit(v, what: str = "vector") -> Point:
    v = np.asarray(v, dtype=float)
    length = norm(v)
    if length < EPS:
        raise ValueError(f"Cannot normalize a zero-length {what}")
    return v / length


def left_normal(v) -> Point:
    """Normal pointing to the visual left of `v` in SVG (y-down) coordinates."""
    return np.array([v[1], -v[0]], dtype=float)


def rotate(v, angle: float) -> Point:
    """Rotate `v` by `angle` radians using the standard rotation matrix."""
    c, s = math.cos(angle), math.sin(angle)
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]], dtype=float)


def wrap_angle(angle: float) -> float:
    """Wrap an angle to the interval [-pi, pi)."""
    a = math.fmod(angle + math.pi, 2.0 * math.pi)
    if a < 0.0:
        a += 2.0 * math.pi
    return a - math.pi


def signed_angle(t0, t1) -> float:
    """Signed angle from unit vector `t0` to unit vector `t1` in (-pi, pi]."""
    return math.atan2(cross(t0, t1), dot(t0, t1))


def signed_area(points) -> float:
    """Shoelace signed area of a closed polyline (positive = clockwise in SVG y-down)."""
    pts = np.asarray(points, dtype=float)
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def polyline_length(points) -> float:
    pts = np.asarray(points, dtype=float)
    if len(pts) < 2:
        return 0.0
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


def line_intersection(p, d, q, e):
    """Intersect line `p + s*d` with line `q + u*e`.

    Returns (point, s, u) or None when the directions are parallel.
    """
    denom = cross(d, e)
    if abs(denom) < 1e-12:
        return None
    w = np.asarray(q, dtype=float) - np.asarray(p, dtype=float)
    s = cross(w, e) / denom
    u = cross(w, d) / denom
    point = np.asarray(p, dtype=float) + s * np.asarray(d, dtype=float)
    return point, s, u


def sample_arc(center, radius: float, start_angle: float, sweep: float, tol: float = 0.02) -> np.ndarray:
    """Sample a circular arc so that the chord error stays below `tol` mm."""
    if radius <= 0.0:
        raise ValueError("Arc radius must be positive")
    if tol <= 0.0:
        raise ValueError("tolerance must be positive")
    step = math.sqrt(8.0 * tol / radius)
    segments = max(2, int(math.ceil(abs(sweep) / max(step, 1e-9))))
    angles = start_angle + np.linspace(0.0, sweep, segments + 1)
    c = np.asarray(center, dtype=float)
    return c[None, :] + radius * np.column_stack([np.cos(angles), np.sin(angles)])


def point_in_polygon(point, polygon) -> bool:
    """Even-odd ray casting test: True when `point` lies inside `polygon`."""
    x, y = float(point[0]), float(point[1])
    poly = np.asarray(polygon, dtype=float)
    xi, yi = poly[:, 0], poly[:, 1]
    xj, yj = np.roll(xi, 1), np.roll(yi, 1)
    crosses = (yi > y) != (yj > y)
    denominator = yj - yi
    safe = np.where(denominator == 0.0, 1e-300, denominator)
    x_intersection = (xj - xi) * (y - yi) / safe + xi
    return bool(np.sum(crosses & (x < x_intersection)) % 2 == 1)


def _segments(points, closed: bool) -> tuple[np.ndarray, np.ndarray]:
    pts = np.asarray(points, dtype=float)
    if closed:
        return pts, np.roll(pts, -1, axis=0)
    return pts[:-1], pts[1:]


def polylines_intersect(poly_a, poly_b, closed_a: bool = True, closed_b: bool = True) -> bool:
    """Return True when any segment of `poly_a` intersects or touches a segment of `poly_b`."""
    a1, a2 = _segments(poly_a, closed_a)
    b1, b2 = _segments(poly_b, closed_b)
    if len(a1) == 0 or len(b1) == 0:
        return False
    d1 = a2 - a1
    d2 = b2 - b1
    denom = d1[:, None, 0] * d2[None, :, 1] - d1[:, None, 1] * d2[None, :, 0]
    w = b1[None, :, :] - a1[:, None, :]
    valid = np.abs(denom) > 1e-15
    safe = np.where(valid, denom, 1.0)
    t = (w[:, :, 0] * d2[None, :, 1] - w[:, :, 1] * d2[None, :, 0]) / safe
    u = (w[:, :, 0] * d1[:, None, 1] - w[:, :, 1] * d1[:, None, 0]) / safe
    hit = valid & (t >= -1e-9) & (t <= 1.0 + 1e-9) & (u >= -1e-9) & (u <= 1.0 + 1e-9)
    return bool(np.any(hit))


def has_self_intersection(points, closed: bool = True) -> bool:
    """Detect proper crossings between non-adjacent segments of a polyline."""
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    if n < 4:
        return False
    if closed:
        segments = n
        a = pts
        b = np.roll(pts, -1, axis=0)
    else:
        segments = n - 1
        a = pts[:-1]
        b = pts[1:]
    eps = 1e-9
    for i in range(segments - 1):
        j = np.arange(i + 2, segments)
        if closed and i == 0:
            j = j[j != segments - 1]
        if j.size == 0:
            continue
        p1, p2 = a[i], b[i]
        p3, p4 = a[j], b[j]
        d1 = p2 - p1
        d2 = p4 - p3
        denom = d1[0] * d2[:, 1] - d1[1] * d2[:, 0]
        ok = np.abs(denom) > 1e-14
        if not np.any(ok):
            continue
        w = p3 - p1
        safe = np.where(ok, denom, 1.0)
        t = (w[:, 0] * d2[:, 1] - w[:, 1] * d2[:, 0]) / safe
        u = (w[:, 0] * d1[1] - w[:, 1] * d1[0]) / safe
        hit = ok & (t > eps) & (t < 1.0 - eps) & (u > eps) & (u < 1.0 - eps)
        if np.any(hit):
            return True
    return False
