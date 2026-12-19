"""Pattern piece builder: chain points with connection types and seam allowances."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from .curves import Biarc, CircularArc, Curve, Line, Parabola, TangentArc
from .geometry import (
    as_point,
    dot,
    has_self_intersection,
    norm,
    signed_area,
    unit,
    wrap_angle,
)
from .offset import build_cut_polyline

JoinStyle = Literal["miter", "bevel", "round"]
Side = Literal["left", "right"]


@dataclass
class _CornerSpec:
    radius: float
    allowance: float | None = None


@dataclass
class _Step:
    target: np.ndarray
    kind: str
    params: dict[str, Any]
    allowance: float
    corner: _CornerSpec | None
    label: str | None


@dataclass
class EdgeInfo:
    index: int
    kind: str
    allowance: float
    length: float
    start: np.ndarray
    end: np.ndarray
    points: np.ndarray
    info: dict[str, Any] = field(default_factory=dict)
    label: str | None = None

    @property
    def name(self) -> str:
        return self.label or f"e{self.index}"

    def describe(self) -> str:
        parts = [f"{self.name} [{self.kind}]", f"length {self.length:.2f} mm", f"allowance {self.allowance:g} mm"]
        if self.kind == "biarc":
            radii = self.info.get("radii", ())
            parts.append("R=" + "/".join(f"{r:.2f}" if r is not None else "line" for r in radii) + " mm")
        elif "radius" in self.info:
            parts.append(f"R={self.info['radius']:.2f} mm")
        if "sag" in self.info:
            parts.append(f"sag={self.info['sag']:g} mm")
        return ", ".join(parts)


@dataclass
class JointInfo:
    index: int
    point: np.ndarray
    kink_deg: float
    smooth: bool
    from_edge: int
    to_edge: int


@dataclass
class BuildResult:
    name: str
    label: str
    closed: bool
    stitch: np.ndarray
    cut: np.ndarray
    edges: list[EdgeInfo]
    joints: list[JointInfo]
    warnings: list[str]
    join_style: str
    miter_limit: float

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        all_pts = np.vstack([self.stitch, self.cut])
        return all_pts.min(axis=0), all_pts.max(axis=0)

    @property
    def size(self) -> np.ndarray:
        low, high = self.bounds
        return high - low

    @property
    def area(self) -> float:
        return abs(signed_area(self.stitch)) if self.closed else 0.0

    def summary(self) -> str:
        state = "closed" if self.closed else "open"
        lines = [f"Piece '{self.name}' ({self.label}) - {state}"]
        width, height = self.size
        lines.append(f"  size stitch+cut: {width:.2f} x {height:.2f} mm")
        if self.closed:
            lines.append(f"  stitch area: {self.area / 100.0:.2f} cm^2")
        for edge in self.edges:
            lines.append(f"  {edge.describe()}")
        non_smooth = [joint for joint in self.joints if not joint.smooth]
        if non_smooth:
            described = ", ".join(
                f"after e{joint.from_edge} ({joint.kink_deg:.1f} deg)" for joint in non_smooth
            )
            lines.append(f"  sharp joints: {described}")
        else:
            lines.append("  joints: all smooth")
        for warning in self.warnings:
            lines.append(f"  warning: {warning}")
        return "\n".join(lines)


def _check_allowance(value, name: str = "allowance") -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise ValueError(f"{name} must be a non-negative number of mm, got {value!r}")
    return number


def _check_corner(radius, allowance) -> _CornerSpec | None:
    if radius is None:
        if allowance is not None:
            raise ValueError("corner_allowance requires corner_radius")
        return None
    number = float(radius)
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError(f"corner_radius must be a positive number of mm, got {radius!r}")
    if allowance is None:
        return _CornerSpec(radius=number, allowance=None)
    return _CornerSpec(radius=number, allowance=_check_allowance(allowance, "corner_allowance"))


class Piece:
    """Closed or open pattern piece described as a chain of points and connections.

    Each connection method adds the next point and specifies how it is joined
    to the previous point (`line_to`, `parabola_to`, `tangent_arc_to`,
    `biarc_to`) together with that edge's seam `allowance`. Passing
    `corner_radius` rounds the sharp corner at the target point; the outgoing
    edge (the next connection) is trimmed accordingly.
    """

    def __init__(
        self,
        name: str,
        *,
        label: str | None = None,
        join_style: JoinStyle = "miter",
        miter_limit: float = 4.0,
        tolerance: float = 0.02,
        offset_side: Side = "left",
    ):
        if not isinstance(name, str) or not name:
            raise ValueError("Piece name must be a non-empty string")
        if join_style not in ("miter", "bevel", "round"):
            raise ValueError("join_style must be 'miter', 'bevel' or 'round'")
        if not math.isfinite(miter_limit) or miter_limit <= 1.0:
            raise ValueError("miter_limit must be a finite number greater than 1")
        if not math.isfinite(tolerance) or tolerance <= 0.0:
            raise ValueError("tolerance must be a positive number of mm")
        if offset_side not in ("left", "right"):
            raise ValueError("offset_side must be 'left' or 'right'")
        self.name = name
        self.label = label if label is not None else name
        self.join_style = join_style
        self.miter_limit = float(miter_limit)
        self.tolerance = float(tolerance)
        self.offset_side = offset_side
        self._start: np.ndarray | None = None
        self._start_corner: _CornerSpec | None = None
        self._steps: list[_Step] = []
        self._closed = False

    # ------------------------------------------------------------------ builder

    def start(self, point, *, corner_radius=None, corner_allowance=None) -> "Piece":
        if self._start is not None:
            raise ValueError("start() has already been called")
        self._start = as_point(point)
        self._start_corner = _check_corner(corner_radius, corner_allowance)
        return self

    def line_to(
        self, point, *, allowance=0.0, corner_radius=None, corner_allowance=None, label: str | None = None
    ) -> "Piece":
        return self._add("line", point, {}, allowance, corner_radius, corner_allowance, label)

    def parabola_to(
        self,
        point,
        *,
        sag,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        label: str | None = None,
    ) -> "Piece":
        sag_value = float(sag)
        if not math.isfinite(sag_value):
            raise ValueError("sag must be a finite number of mm")
        return self._add("parabola", point, {"sag": sag_value}, allowance, corner_radius, corner_allowance, label)

    def tangent_arc_to(
        self, point, *, allowance=0.0, corner_radius=None, corner_allowance=None, label: str | None = None
    ) -> "Piece":
        return self._add("tangent_arc", point, {}, allowance, corner_radius, corner_allowance, label)

    def biarc_to(
        self,
        point,
        *,
        allowance=0.0,
        split=0.5,
        corner_radius=None,
        corner_allowance=None,
        label: str | None = None,
    ) -> "Piece":
        split_value = float(split)
        if not (0.0 < split_value < 1.0):
            raise ValueError("split must be strictly between 0 and 1")
        return self._add("biarc", point, {"split": split_value}, allowance, corner_radius, corner_allowance, label)

    def close(self, *, allowance=0.0, label: str | None = None) -> "Piece":
        if self._start is None:
            raise ValueError("Call start() before close()")
        if self._closed:
            raise ValueError("The piece is already closed")
        if not self._steps:
            raise ValueError("Add at least one connection before close()")
        return self._add("line", self._start, {}, allowance, None, None, label)

    def _add(self, kind, point, params, allowance, corner_radius, corner_allowance, label) -> "Piece":
        if self._start is None:
            raise ValueError("Call start() before adding connections")
        if self._closed:
            raise ValueError("The piece is already closed; no more connections can be added")
        target = as_point(point)
        allowance_value = _check_allowance(allowance)
        corner = _check_corner(corner_radius, corner_allowance)
        previous = self._steps[-1].target if self._steps else self._start
        if norm(target - previous) < 1e-9:
            raise ValueError(f"Point ({target[0]:g}, {target[1]:g}) repeats the previous point; zero-length edges are not allowed")
        closing = norm(target - self._start) < 1e-7
        if closing:
            if corner is not None:
                raise ValueError(
                    "A rounded corner at the start point must be set with start(..., corner_radius=...), "
                    "not on the closing connection"
                )
            self._steps.append(_Step(target=self._start.copy(), kind=kind, params=params, allowance=allowance_value, corner=None, label=label))
            self._closed = True
        else:
            self._steps.append(_Step(target=target, kind=kind, params=params, allowance=allowance_value, corner=corner, label=label))
        return self

    # -------------------------------------------------------------------- build

    def build(self) -> BuildResult:
        if self._start is None:
            raise ValueError("Piece has no start point; call start() first")
        if not self._steps:
            raise ValueError("Piece has no connections; add at least one connection")
        steps = self._steps
        n_edges = len(steps)
        closed = self._closed
        targets = [step.target for step in steps]
        if closed:
            if n_edges < 2:
                raise ValueError("A closed piece needs at least two connections")
            vertices = [self._start] + targets[:-1]
        else:
            vertices = [self._start] + targets

        def vertex(i: int) -> np.ndarray:
            if closed:
                return vertices[i % n_edges]
            return vertices[i]

        # Corner specifications: corner_at[j] belongs to vertex j.
        corner_at: list[_CornerSpec | None] = [None] * n_edges
        if closed:
            corner_at[0] = self._start_corner
            for j in range(1, n_edges):
                corner_at[j] = steps[j - 1].corner
        else:
            if self._start_corner is not None:
                raise ValueError(
                    "corner_radius on start() is only supported for closed pieces "
                    "(an open piece has no incoming edge to round at the start)"
                )
            for j in range(1, n_edges):
                corner_at[j] = steps[j - 1].corner
            if steps[-1].corner is not None:
                raise ValueError(
                    "corner_radius on the last connection of an open piece has no outgoing edge to round"
                )

        # Resolve raw edge geometry; tangents of tangent arcs and biarcs depend on neighbours.
        geom: list[Curve | None] = [None] * n_edges
        if not closed:
            if steps[0].kind in ("tangent_arc", "biarc"):
                raise ValueError(
                    f"e0 ({steps[0].kind}): the first connection of an open piece has no previous edge "
                    "to take its start tangent from"
                )
            if steps[-1].kind == "biarc":
                raise ValueError(
                    f"e{n_edges - 1} (biarc): the last connection of an open piece needs a following edge "
                    "to take its end tangent from"
                )

        warnings: list[str] = []
        for _ in range(n_edges + 2):
            if all(item is not None for item in geom):
                break
            progress = False
            for i in range(n_edges):
                if geom[i] is not None:
                    continue
                spec = steps[i]
                p0 = vertex(i)
                p1 = vertex(i + 1)
                prev_curve = geom[(i - 1) % n_edges] if (closed or i > 0) else None
                next_curve = geom[(i + 1) % n_edges] if (closed or i + 1 < n_edges) else None
                curve: Curve | None = None
                try:
                    if spec.kind == "line":
                        curve = Line(p0, p1)
                    elif spec.kind == "parabola":
                        curve = Parabola(p0, p1, spec.params["sag"], self.tolerance)
                    elif spec.kind == "tangent_arc":
                        if prev_curve is not None:
                            curve = TangentArc.fit(p0, p1, prev_curve.end_tangent(), self.tolerance)
                    elif spec.kind == "biarc":
                        if prev_curve is not None and next_curve is not None:
                            curve = Biarc.fit(
                                p0,
                                p1,
                                prev_curve.end_tangent(),
                                next_curve.start_tangent(),
                                spec.params["split"],
                                self.tolerance,
                            )
                    else:
                        raise ValueError(f"unknown connection type {spec.kind!r}")
                except ValueError as exc:
                    target_text = f"({p1[0]:g}, {p1[1]:g})"
                    raise ValueError(f"e{i} ({spec.kind} to {target_text}): {exc}") from exc
                if curve is not None:
                    geom[i] = curve
                    progress = True
            if all(item is not None for item in geom):
                break
            if not progress:
                unresolved = [f"e{i} ({steps[i].kind})" for i, item in enumerate(geom) if item is None]
                raise ValueError(
                    "Cannot resolve edge tangents (cyclic dependency): "
                    + ", ".join(unresolved)
                    + ". Precede tangent_arc_to()/biarc_to() with a line or parabola (or another resolved edge)."
                )
        if any(item is None for item in geom):
            raise RuntimeError("Internal error: unresolved edge geometry")
        raw: list[Curve] = [item for item in geom if item is not None]

        # Rounded corners: compute trim lengths, fillet arcs and validate fit.
        trims_start = [0.0] * n_edges
        trims_end = [0.0] * n_edges
        fillets: dict[int, tuple[CircularArc, float]] = {}
        for j in range(n_edges):
            spec = corner_at[j]
            if spec is None:
                continue
            incoming = (j - 1) % n_edges if closed else j - 1
            outgoing = j % n_edges if closed else j
            curve_in = raw[incoming]
            curve_out = raw[outgoing]
            if curve_in.kind != "line" or curve_out.kind != "line":
                raise ValueError(
                    f"corner_radius at vertex p{j}: rounded corners are only supported between two straight "
                    f"lines (incoming: {curve_in.kind}, outgoing: {curve_out.kind}); use tangent_arc_to() "
                    "or biarc_to() for smooth transitions involving curves"
                )
            assert isinstance(curve_in, Line) and isinstance(curve_out, Line)
            u_in = curve_in._dir
            u_out = curve_out._dir
            ray_back = -u_in
            cos_theta = max(-1.0, min(1.0, dot(ray_back, u_out)))
            theta = math.acos(cos_theta)
            if theta > math.pi - 1e-4:
                warnings.append(f"corner at p{j} is straight; corner_radius {spec.radius:g} mm ignored")
                continue
            if theta < 1e-4:
                raise ValueError(f"corner at p{j} is too sharp to round (interior angle {math.degrees(theta):.2f} deg)")
            radius = spec.radius
            trim = radius / math.tan(0.5 * theta)
            trims_end[incoming] += trim
            trims_start[outgoing] += trim
            corner_point = vertex(j)
            bisector = unit(ray_back + u_out, "corner bisector")
            center = corner_point + bisector * (radius / math.sin(0.5 * theta))
            t1 = corner_point - u_in * trim
            t2 = corner_point + u_out * trim
            a1 = math.atan2(t1[1] - center[1], t1[0] - center[0])
            a2 = math.atan2(t2[1] - center[1], t2[0] - center[0])
            sweep = wrap_angle(a2 - a1)
            arc = CircularArc(center, radius, a1, sweep, self.tolerance, kind="fillet_arc")
            fillet_allowance = spec.allowance if spec.allowance is not None else steps[incoming].allowance
            fillets[j] = (arc, fillet_allowance)

        for i in range(n_edges):
            total_trim = trims_start[i] + trims_end[i]
            if total_trim > 0.0 and total_trim > raw[i].length + 1e-7:
                raise ValueError(
                    f"corner_radius too large: edge e{i} is {raw[i].length:.2f} mm long but corner rounding "
                    f"needs {total_trim:.2f} mm in total; reduce the corner radius"
                )

        # Assemble final edges (trimmed lines with fillet arcs inserted).
        final_edges: list[Curve] = []
        final_allowances: list[float] = []
        final_labels: list[str | None] = []
        for i in range(n_edges):
            curve = raw[i]
            allowance = steps[i].allowance
            label = steps[i].label
            if curve.kind == "line" and (trims_start[i] > 0.0 or trims_end[i] > 0.0):
                assert isinstance(curve, Line)
                new_length = curve.length - trims_start[i] - trims_end[i]
                if new_length > 1e-7:
                    new_p0 = curve.p0 + curve._dir * trims_start[i]
                    new_p1 = curve.p1 - curve._dir * trims_end[i]
                    final_edges.append(Line(new_p0, new_p1))
                    final_allowances.append(allowance)
                    final_labels.append(label)
                # else: the line is completely consumed by the two adjacent fillets
            else:
                final_edges.append(curve)
                final_allowances.append(allowance)
                final_labels.append(label)
            end_vertex = (i + 1) % n_edges if closed else i + 1
            if end_vertex in fillets:
                arc, arc_allowance = fillets[end_vertex]
                final_edges.append(arc)
                final_allowances.append(arc_allowance)
                final_labels.append(None)

        m = len(final_edges)
        if m == 0:
            raise ValueError("Piece has no usable edges after corner processing")
        if closed and m < 2:
            raise ValueError("A closed piece needs at least two edges")
        joint_count = m if closed else m - 1
        for i in range(joint_count):
            nxt = (i + 1) % m
            gap = norm(final_edges[nxt].start_point - final_edges[i].end_point)
            if gap > 1e-5:
                raise RuntimeError(f"Internal geometry error: gap of {gap:.6f} mm between edges e{i} and e{nxt}")

        # Stitch polyline.
        if closed:
            stitch = np.vstack([curve.points[:-1] for curve in final_edges])
        else:
            chunks = [final_edges[0].points] + [curve.points[1:] for curve in final_edges[1:]]
            stitch = np.vstack(chunks)

        # Joint report (kink angles between consecutive edges).
        joints: list[JointInfo] = []
        for i in range(joint_count):
            nxt = (i + 1) % m
            tangent_a = final_edges[i].end_tangent()
            tangent_b = final_edges[nxt].start_tangent()
            angle = math.degrees(math.acos(max(-1.0, min(1.0, dot(tangent_a, tangent_b)))))
            joints.append(
                JointInfo(
                    index=i,
                    point=final_edges[i].end_point.copy(),
                    kink_deg=angle,
                    smooth=angle < 0.05,
                    from_edge=i,
                    to_edge=nxt,
                )
            )

        # Cut polyline (seam allowance offset).
        cut, cut_warnings = build_cut_polyline(
            final_edges,
            final_allowances,
            stitch,
            closed,
            side=self.offset_side,
            join_style=self.join_style,
            miter_limit=self.miter_limit,
            tolerance=self.tolerance,
        )
        warnings.extend(cut_warnings)
        if closed and has_self_intersection(cut, closed=True):
            warnings.append("cut line self-intersects; check seam allowances at concave corners")

        edge_infos = [
            EdgeInfo(
                index=i,
                kind=curve.kind,
                allowance=final_allowances[i],
                length=curve.length,
                start=curve.start_point.copy(),
                end=curve.end_point.copy(),
                points=curve.points.copy(),
                info=dict(curve.info),
                label=final_labels[i],
            )
            for i, curve in enumerate(final_edges)
        ]
        return BuildResult(
            name=self.name,
            label=self.label,
            closed=closed,
            stitch=stitch,
            cut=cut,
            edges=edge_infos,
            joints=joints,
            warnings=warnings,
            join_style=self.join_style,
            miter_limit=self.miter_limit,
        )
