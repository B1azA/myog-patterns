"""Seam-allowance offsetting of pattern edges and joining at corners."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .curves import Biarc, Catenary, CircularArc, Curve, Line, Parabola, PolylineCurve, RoundedPolylineCurve, SampledCurve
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


def _offset_rounded_polyline(
    curve: RoundedPolylineCurve,
    allowance: float,
    side_sign: float,
    tol: float,
    join_style: str,
    miter_limit: float,
) -> OffsetCurve:
    """Exact offset of a polyline with circular fillets at its internal bends."""
    if allowance <= 1e-12:
        return OffsetCurve(curve.points.copy(), curve.start_tangent(), curve.end_tangent(), curve.length)
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]] = []
    for component in curve.components:
        if component["type"] == "line":
            direction = component["dir"]
            normal = left_normal(direction) * (side_sign * allowance)
            part = np.array(
                [component["start"] + normal, component["end"] + normal],
                dtype=float,
            )
            parts.append((part, direction.copy(), direction.copy(), None))
        else:
            radius = float(component["radius"])
            sweep = float(component["sweep"])
            arc_sign = 1.0 if sweep > 0.0 else -1.0
            new_radius = radius + arc_sign * side_sign * allowance
            center = np.asarray(component["center"], dtype=float)
            start_angle = float(component["start_angle"])
            if new_radius <= 1e-7:
                # The offset collapses the fillet on the inner side of the turn:
                # remember the original corner so the neighbouring offset lines join.
                if parts:
                    parts[-1] = (parts[-1][0], parts[-1][1], parts[-1][2], component["corner"])
                continue
            part = sample_arc(center, new_radius, start_angle, sweep, tol)
            start_tangent = np.array([-math.sin(start_angle), math.cos(start_angle)]) * arc_sign
            end_angle = start_angle + sweep
            end_tangent = np.array([-math.sin(end_angle), math.cos(end_angle)]) * arc_sign
            parts.append((part, start_tangent, end_tangent, None))
    if not parts:
        raise ValueError("rounded polyline offset collapsed completely")
    out: list[np.ndarray] = [pt for pt in parts[0][0]]
    prev_end_tangent = parts[0][2]
    for index in range(1, len(parts)):
        part, start_tangent, end_tangent, _unused = parts[index]
        point_a = out[-1]
        point_b = part[0]
        turn_denom = float(cross(prev_end_tangent, start_tangent))
        turn_cos = float(dot(prev_end_tangent, start_tangent))
        turn = math.atan2(abs(turn_denom), turn_cos)
        if turn >= 1e-4 and norm(point_b - point_a) > 1e-9:
            # A collapsed fillet left a gap between two offset lines: join them
            # like a sharp corner using the piece join style.
            joined = False
            if join_style in ("miter", "round") and abs(turn_denom) > 1e-9:
                w = point_b - point_a
                s = float(cross(w, start_tangent) / turn_denom)
                intersection = point_a + s * prev_end_tangent
                limit = miter_limit * allowance
                if norm(intersection - point_a) <= limit + 1e-9 and norm(intersection - point_b) <= limit + 1e-9:
                    out[-1] = intersection
                    part = part.copy()
                    part[0] = intersection
                    joined = True
            if not joined:
                pass  # bevel: keep the straight connector between point_a and point_b
        for point in part:
            if norm(point - out[-1]) > 1e-9:
                out.append(point)
        prev_end_tangent = end_tangent
    result = np.asarray(out, dtype=float)
    length = float(np.sum(np.linalg.norm(np.diff(result, axis=0), axis=1)))
    return OffsetCurve(result, curve.start_tangent(), curve.end_tangent(), length)


def _offset_polyline(
    curve: PolylineCurve,
    allowance: float,
    side_sign: float,
    join_style: str,
    miter_limit: float,
) -> OffsetCurve:
    """Offset a sharp polyline edge, joining internal corners by the piece join style."""
    pts = curve.points
    dirs = curve._dirs
    n_segments = len(dirs)
    if allowance <= 1e-12:
        return OffsetCurve(pts.copy(), curve.start_tangent(), curve.end_tangent(), curve.length)
    normals = np.column_stack([dirs[:, 1], -dirs[:, 0]]) * side_sign
    starts = [pts[i] + normals[i] * allowance for i in range(n_segments)]
    ends = [pts[i + 1] + normals[i] * allowance for i in range(n_segments)]
    extras: dict[int, list[np.ndarray]] = {}
    for i in range(n_segments - 1):
        vertex = pts[i + 1]
        point_a = ends[i]
        point_b = starts[i + 1]
        tangent_a = dirs[i]
        tangent_b = dirs[i + 1]
        sin_turn = float(cross(tangent_a, tangent_b))
        cos_turn = float(dot(tangent_a, tangent_b))
        turn = math.atan2(abs(sin_turn), cos_turn)
        if turn < 1e-4:
            starts[i + 1] = point_a
            ends[i] = point_a
            continue
        if join_style == "round" and side_sign * sin_turn > 1e-9:
            va = point_a - vertex
            vb = point_b - vertex
            if abs(norm(va) - allowance) < 1e-6 and abs(norm(vb) - allowance) < 1e-6:
                ang_a = math.atan2(va[1], va[0])
                ang_b = math.atan2(vb[1], vb[0])
                delta = wrap_angle(ang_b - ang_a)
                if abs(delta) > 1e-9:
                    step = math.sqrt(8.0 * 0.02 / max(allowance, 1e-6))
                    count = max(2, int(math.ceil(abs(delta) / max(step, 1e-6))))
                    angs = ang_a + np.linspace(0.0, delta, count + 1)
                    arc_pts = vertex[None, :] + allowance * np.column_stack([np.cos(angs), np.sin(angs)])
                    extras[i] = list(arc_pts[1:-1])
                    continue
        if join_style in ("miter", "round"):
            denom = float(cross(tangent_a, tangent_b))
            if abs(denom) > 1e-9:
                s = float(cross(point_b - point_a, tangent_b) / denom)
                x = point_a + s * tangent_a
                limit = miter_limit * allowance
                if norm(x - point_a) <= limit + 1e-9 and norm(x - point_b) <= limit + 1e-9:
                    ends[i] = x
                    starts[i + 1] = x
    out: list[np.ndarray] = []
    for i in range(n_segments):
        segment_points = [starts[i], ends[i]]
        for point in segment_points:
            if not out or norm(point - out[-1]) > 1e-9:
                out.append(point)
        if i in extras:
            for point in extras[i]:
                if not out or norm(point - out[-1]) > 1e-9:
                    out.append(point)
    if len(out) < 2:
        raise ValueError("polyline offset collapsed to fewer than two points")
    result = np.asarray(out, dtype=float)
    length = float(np.sum(np.linalg.norm(np.diff(result, axis=0), axis=1)))
    return OffsetCurve(result, curve.start_tangent(), curve.end_tangent(), length)


def _remove_self_intersections(points) -> np.ndarray:
    """Trim self-intersecting loops from a sampled offset polyline (tight inner bends)."""
    pts = np.asarray(points, dtype=float)
    for _ in range(200):
        if len(pts) < 4:
            break
        segments = len(pts) - 1
        clipped = False
        for i in range(segments - 1):
            p1 = pts[i]
            p2 = pts[i + 1]
            d1 = p2 - p1
            for j in range(i + 2, segments):
                p3 = pts[j]
                p4 = pts[j + 1]
                d2 = p4 - p3
                denom = float(d1[0] * d2[1] - d1[1] * d2[0])
                if abs(denom) < 1e-14:
                    continue
                w = p3 - p1
                t = float(w[0] * d2[1] - w[1] * d2[0]) / denom
                u = float(w[0] * d1[1] - w[1] * d1[0]) / denom
                eps = 1e-7
                if eps < t < 1.0 - eps and eps < u < 1.0 - eps:
                    intersection = p1 + t * d1
                    merged = list(pts[: i + 1]) + [intersection] + list(pts[j + 1 :])
                    cleaned = [merged[0]]
                    for point in merged[1:]:
                        if norm(point - cleaned[-1]) > 1e-9:
                            cleaned.append(point)
                    if len(cleaned) >= 2:
                        pts = np.asarray(cleaned, dtype=float)
                    clipped = True
                    break
            if clipped:
                break
        if not clipped:
            break
    return pts


def offset_curve(
    curve: Curve,
    allowance: float,
    side_sign: float,
    tol: float,
    *,
    join_style: str = "miter",
    miter_limit: float = 4.0,
) -> OffsetCurve:
    """Offset a single edge by `allowance` along side_sign * left_normal(travel)."""
    a = float(allowance)
    if isinstance(curve, Line):
        normal = left_normal(curve._dir) * side_sign
        pts = np.array([curve.p0 + normal * a, curve.p1 + normal * a])
        return OffsetCurve(pts, curve._dir.copy(), curve._dir.copy(), curve.length)
    if isinstance(curve, RoundedPolylineCurve):
        return _offset_rounded_polyline(
            curve, a, side_sign, tol, join_style, miter_limit
        )
    if isinstance(curve, PolylineCurve):
        return _offset_polyline(curve, a, side_sign, join_style, miter_limit)
    if isinstance(curve, Biarc):
        parts = [
            offset_curve(c, a, side_sign, tol, join_style=join_style, miter_limit=miter_limit)
            for c in curve.components
        ]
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
    if isinstance(curve, (Parabola, Catenary, SampledCurve)):
        if a <= 1e-12:
            return OffsetCurve(curve.points.copy(), curve.start_tangent(), curve.end_tangent(), curve.length)
        tangent = curve.unit_tangents()
        normals = np.column_stack([tangent[:, 1], -tangent[:, 0]]) * side_sign
        raw_pts = curve.points + normals * a
        pts = _remove_self_intersections(raw_pts)
        length = float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))
        return OffsetCurve(pts, curve.start_tangent(), curve.end_tangent(), length)
    raise TypeError(f"Unsupported curve type: {type(curve).__name__}")


def _assemble_offsets(
    edges: list[Curve],
    allowances: list[float],
    offs: list[OffsetCurve],
    side_sign: float,
    closed: bool,
    join_style: str,
    miter_limit: float,
    tolerance: float,
    miter_unequal: bool = False,
) -> list[np.ndarray]:
    """Join already-offset curves at corners using the piece join rules."""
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
        can_miter = same_allowance or miter_unequal
        if can_miter and join_style in ("miter", "round") and max(allow_i, allow_j) > 1e-9:
            if same_allowance and join_style == "round" and side_sign * sin_turn > 1e-9:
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
    return out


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
    inward: bool = False,
    miter_unequal: bool = False,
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
        base_sign = 1.0 if signed_area(stitch) > 0.0 else -1.0
        side_sign = -base_sign if inward else base_sign
    else:
        side_sign = 1.0 if side == "left" else -1.0

    offs = [
        offset_curve(
            curve,
            allow,
            side_sign,
            tolerance,
            join_style=join_style,
            miter_limit=miter_limit,
        )
        for curve, allow in zip(edges, allowances)
    ]
    out = _assemble_offsets(
        edges,
        allowances,
        offs,
        side_sign,
        closed,
        join_style,
        miter_limit,
        tolerance,
        miter_unequal=miter_unequal,
    )
    if closed:
        if len(out) > 1 and norm(out[-1] - out[0]) < 1e-7:
            out.pop()
        if len(out) < 3:
            raise ValueError("cut line collapsed to fewer than 3 points; check the seam allowances")
    else:
        if len(out) < 2:
            raise ValueError("cut line collapsed to fewer than 2 points; check the seam allowances")
    return np.array(out, dtype=float), warnings


def offset_run(
    edges: list[Curve],
    allowance: float,
    side_sign: float,
    *,
    closed: bool,
    join_style: str = "miter",
    miter_limit: float = 4.0,
    tolerance: float = 0.02,
) -> np.ndarray:
    """Offset a contiguous run of edges by a constant distance and join corners."""
    edge_list = list(edges)
    if not edge_list:
        raise ValueError("offset_run needs at least one edge")
    a = float(allowance)
    if not math.isfinite(a) or a <= 0.0:
        raise ValueError("offset_run allowance must be positive")
    offs = [
        offset_curve(
            curve,
            a,
            side_sign,
            tolerance,
            join_style=join_style,
            miter_limit=miter_limit,
        )
        for curve in edge_list
    ]
    out = _assemble_offsets(
        edge_list,
        [a] * len(edge_list),
        offs,
        side_sign,
        closed,
        join_style,
        miter_limit,
        tolerance,
    )
    if closed:
        if len(out) > 1 and norm(out[-1] - out[0]) < 1e-7:
            out.pop()
        if len(out) < 3:
            raise ValueError("fold line collapsed to fewer than 3 points; check the fold widths")
    else:
        if len(out) < 2:
            raise ValueError("fold line collapsed to fewer than 2 points; check the fold widths")
    return np.array(out, dtype=float)
