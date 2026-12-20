"""Pattern piece builder: chain points with connection types and seam allowances."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from .curves import Biarc, Catenary, CircularArc, Curve, Line, Parabola, TangentArc
from .geometry import (
    as_point,
    dot,
    has_self_intersection,
    left_normal,
    norm,
    signed_area,
    unit,
    wrap_angle,
)
from .offset import build_cut_polyline

JoinStyle = Literal["miter", "bevel", "round"]
Side = Literal["left", "right"]


def edge_letter(index: int) -> str:
    """Return the display letter for an edge index: A, B, ..., Z, AA, AB, ..."""
    if index < 0:
        raise ValueError("Edge index must be non-negative")
    letters = ""
    number = index
    while True:
        letters = chr(ord("A") + number % 26) + letters
        number = number // 26 - 1
        if number < 0:
            return letters


@dataclass(frozen=True)
class Notch:
    """Notch specification for one connection.

    Give exactly one of:
      at       - position as a fraction (0..1) of the edge's stitch length
      distance - position in mm from the start of the edge
    """

    at: float | None = None
    distance: float | None = None
    label: str | None = None

    def __post_init__(self) -> None:
        if (self.at is None) == (self.distance is None):
            raise ValueError("Notch needs exactly one of 'at' (fraction 0..1) or 'distance' (mm)")
        if self.at is not None:
            value = float(self.at)
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"Notch 'at' must be a fraction between 0 and 1, got {self.at!r}")
            object.__setattr__(self, "at", value)
        if self.distance is not None:
            value = float(self.distance)
            if not math.isfinite(value) or value < 0.0:
                raise ValueError(f"Notch 'distance' must be a non-negative number of mm, got {self.distance!r}")
            object.__setattr__(self, "distance", value)
        if self.label is not None and not isinstance(self.label, str):
            raise ValueError("Notch label must be a string or None")


def _normalize_notches(notches) -> list[Notch]:
    if notches is None:
        return []
    if isinstance(notches, (Notch, int, float)):
        notches = [notches]
    result: list[Notch] = []
    for item in notches:
        if isinstance(item, Notch):
            result.append(item)
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            result.append(Notch(at=float(item)))
        else:
            raise ValueError(f"notches must contain fractions (0..1) or Notch objects, got {item!r}")
    return result


@dataclass
class NotchMark:
    """A notch evaluated on the stitch line of a built piece."""

    edge: int
    at: float
    distance: float
    point: np.ndarray
    tangent: np.ndarray
    normal: np.ndarray
    allowance: float
    label: str | None = None
    edge_letter: str = ""

    def describe(self) -> str:
        text = f"notch {self.edge_letter} at {self.distance:.1f} mm ({self.at * 100:.0f}%)"
        if self.label:
            text += f" '{self.label}'"
        return text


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
    notches: list[Notch]
    fold: bool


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
    start_tangent: np.ndarray | None = None
    end_tangent: np.ndarray | None = None
    fold: bool = False

    @property
    def name(self) -> str:
        return self.label or f"e{self.index}"

    @property
    def letter(self) -> str:
        return edge_letter(self.index)

    def describe(self) -> str:
        parts = [f"{self.name} [{self.kind}]", f"length {self.length:.2f} mm", f"allowance {self.allowance:g} mm"]
        if self.kind == "biarc":
            radii = self.info.get("radii", ())
            parts.append("R=" + "/".join(f"{r:.2f}" if r is not None else "line" for r in radii) + " mm")
        elif "radius" in self.info:
            parts.append(f"R={self.info['radius']:.2f} mm")
        if "sag" in self.info:
            parts.append(f"sag={self.info['sag']:g} mm")
        if self.fold:
            parts.append("fold")
        return ", ".join(parts)


@dataclass
class JointInfo:
    index: int
    point: np.ndarray
    kink_deg: float
    smooth: bool
    from_edge: int
    to_edge: int


def _locate_on_polyline(points, fraction: float) -> tuple[np.ndarray, np.ndarray]:
    """Return the point and unit tangent at a length fraction of a sampled polyline."""
    pts = np.asarray(points, dtype=float)
    if len(pts) < 2:
        raise ValueError("Edge has no length")
    segments = np.diff(pts, axis=0)
    seg_len = np.linalg.norm(segments, axis=1)
    total = float(seg_len.sum())
    if total < 1e-12:
        raise ValueError("Edge has zero length")
    target = min(max(float(fraction), 0.0), 1.0) * total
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
    outward_sign: float = 1.0
    notches: list[NotchMark] = field(default_factory=list)
    qty: str | None = None
    on_fold: bool = False
    material: str | None = None
    note: str | None = None
    grainline: str | None = None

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

    # -------------------------------------------------------------- notches

    def add_notch(
        self, edge: int, *, at: float | None = None, distance: float | None = None, label: str | None = None
    ) -> NotchMark:
        """Add a notch to an already built piece and return the created mark."""
        if not 0 <= int(edge) < len(self.edges):
            raise ValueError(f"Edge index {edge} is out of range (piece has {len(self.edges)} edges)")
        if (at is None) == (distance is None):
            raise ValueError("add_notch() needs exactly one of 'at' (fraction 0..1) or 'distance' (mm)")
        info = self.edges[int(edge)]
        if at is not None:
            fraction = float(at)
            if not math.isfinite(fraction) or not 0.0 <= fraction <= 1.0:
                raise ValueError(f"Notch 'at' must be a fraction between 0 and 1, got {at!r}")
        else:
            value = float(distance)
            if not math.isfinite(value) or value < 0.0 or value > info.length + 1e-7:
                raise ValueError(
                    f"Notch distance {distance!r} mm is outside edge {info.letter} (length {info.length:.2f} mm)"
                )
            fraction = min(max(value / info.length, 0.0), 1.0)
        point, tangent = _locate_on_polyline(info.points, fraction)
        normal = left_normal(tangent) * self.outward_sign
        mark = NotchMark(
            edge=info.index,
            at=fraction,
            distance=fraction * info.length,
            point=point,
            tangent=tangent,
            normal=normal,
            allowance=info.allowance,
            label=label,
            edge_letter=info.letter,
        )
        self.notches.append(mark)
        return mark

    # ---------------------------------------------------------- transforms

    def renamed(self, name: str, label: str | None = None) -> "BuildResult":
        """Return a copy of the result with a new name (and optionally a new label)."""
        return self._copy(name=name, label=self.label if label is None else label)

    def _copy(self, **overrides) -> "BuildResult":
        values = dict(
            name=self.name,
            label=self.label,
            closed=self.closed,
            stitch=self.stitch,
            cut=self.cut,
            edges=self.edges,
            joints=self.joints,
            warnings=list(self.warnings),
            join_style=self.join_style,
            miter_limit=self.miter_limit,
            outward_sign=self.outward_sign,
            notches=list(self.notches),
            qty=self.qty,
            on_fold=self.on_fold,
            material=self.material,
            note=self.note,
            grainline=self.grainline,
        )
        values.update(overrides)
        return BuildResult(**values)

    def _transformed(self, point_fn, linear: np.ndarray, name: str | None = None) -> "BuildResult":
        def tp(p):
            return point_fn(np.asarray(p, dtype=float))

        def tv(v):
            out = linear @ np.asarray(v, dtype=float)
            length = norm(out)
            return out / length if length > 0 else out

        det_sign = 1.0 if float(np.linalg.det(linear)) >= 0.0 else -1.0
        new_outward = self.outward_sign * det_sign
        new_edges = []
        for edge in self.edges:
            info = dict(edge.info)
            if info.get("center") is not None:
                center = tp(np.asarray(info["center"], dtype=float))
                info["center"] = (float(center[0]), float(center[1]))
            new_edges.append(
                EdgeInfo(
                    index=edge.index,
                    kind=edge.kind,
                    allowance=edge.allowance,
                    length=edge.length,
                    start=tp(edge.start),
                    end=tp(edge.end),
                    points=tp(edge.points),
                    info=info,
                    label=edge.label,
                    start_tangent=tv(edge.start_tangent),
                    end_tangent=tv(edge.end_tangent),
                    fold=edge.fold,
                )
            )
        new_joints = [
            JointInfo(
                index=joint.index,
                point=tp(joint.point),
                kink_deg=joint.kink_deg,
                smooth=joint.smooth,
                from_edge=joint.from_edge,
                to_edge=joint.to_edge,
            )
            for joint in self.joints
        ]
        new_notches = []
        for notch in self.notches:
            tangent = tv(notch.tangent)
            new_notches.append(
                NotchMark(
                    edge=notch.edge,
                    at=notch.at,
                    distance=notch.distance,
                    point=tp(notch.point),
                    tangent=tangent,
                    normal=left_normal(tangent) * new_outward,
                    allowance=notch.allowance,
                    label=notch.label,
                    edge_letter=notch.edge_letter,
                )
            )
        return self._copy(
            name=self.name if name is None else name,
            stitch=tp(self.stitch),
            cut=tp(self.cut),
            edges=new_edges,
            joints=new_joints,
            outward_sign=new_outward,
            notches=new_notches,
            warnings=list(self.warnings),
        )

    def translated(self, dx: float, dy: float) -> "BuildResult":
        """Return a copy shifted by (dx, dy) mm."""
        offset = np.array([float(dx), float(dy)], dtype=float)
        return self._transformed(lambda p: p + offset, np.eye(2))

    def rotated(self, angle_deg: float, origin=(0.0, 0.0)) -> "BuildResult":
        """Return a copy rotated by angle_deg around origin (clockwise on an SVG screen)."""
        angle = math.radians(float(angle_deg))
        pivot = as_point(origin)
        cosine, sine = math.cos(angle), math.sin(angle)
        matrix = np.array([[cosine, -sine], [sine, cosine]], dtype=float)

        def point_fn(p):
            return pivot + (p - pivot) @ matrix.T

        return self._transformed(point_fn, matrix)

    def mirrored(self, axis: str = "x", at: float = 0.0) -> "BuildResult":
        """Return a mirror image. axis='x' flips x (vertical line x=at); axis='y' flips y."""
        if axis not in ("x", "y"):
            raise ValueError("axis must be 'x' or 'y'")
        position = float(at)
        if axis == "x":
            matrix = np.array([[-1.0, 0.0], [0.0, 1.0]], dtype=float)

            def point_fn(p):
                out = p.copy()
                out[..., 0] = 2.0 * position - out[..., 0]
                return out

        else:
            matrix = np.array([[1.0, 0.0], [0.0, -1.0]], dtype=float)

            def point_fn(p):
                out = p.copy()
                out[..., 1] = 2.0 * position - out[..., 1]
                return out

        return self._transformed(point_fn, matrix)

    def mirror_join(self, axis: str = "x", at: float = 0.0) -> "BuildResult":
        """Complete an open half piece into a full symmetric closed piece.

        The mirror line is x = at (axis='x') or y = at (axis='y'). Both ends of
        the open half piece must lie on that line. The mirrored copy is joined
        to the original, including the cut line and notches.
        """
        if self.closed:
            raise ValueError(
                "mirror_join() needs an open half piece: build the half outline without close()"
            )
        if axis not in ("x", "y"):
            raise ValueError("axis must be 'x' or 'y'")
        position = float(at)
        coordinate = 0 if axis == "x" else 1
        tolerance = 1e-5
        if (
            abs(float(self.stitch[0][coordinate]) - position) > tolerance
            or abs(float(self.stitch[-1][coordinate]) - position) > tolerance
        ):
            raise ValueError(
                f"mirror_join(axis={axis!r}, at={position:g}): both ends of the half piece "
                f"must lie on the mirror line ({axis} = {position:g})"
            )
        other = self.mirrored(axis, position)
        matrix = (
            np.array([[-1.0, 0.0], [0.0, 1.0]], dtype=float)
            if axis == "x"
            else np.array([[1.0, 0.0], [0.0, -1.0]], dtype=float)
        )
        half_edges = self.edges
        edge_count = len(half_edges)
        first_half = [
            EdgeInfo(
                index=i,
                kind=edge.kind,
                allowance=edge.allowance,
                length=edge.length,
                start=edge.start.copy(),
                end=edge.end.copy(),
                points=edge.points.copy(),
                info=dict(edge.info),
                label=edge.label,
                start_tangent=edge.start_tangent.copy(),
                end_tangent=edge.end_tangent.copy(),
                fold=edge.fold,
            )
            for i, edge in enumerate(half_edges)
        ]
        second_half = []
        for new_index, edge in enumerate(reversed(other.edges)):
            second_half.append(
                EdgeInfo(
                    index=edge_count + new_index,
                    kind=edge.kind,
                    allowance=edge.allowance,
                    length=edge.length,
                    start=edge.end.copy(),
                    end=edge.start.copy(),
                    points=edge.points[::-1].copy(),
                    info=dict(edge.info),
                    label=edge.label,
                    start_tangent=-edge.end_tangent,
                    end_tangent=-edge.start_tangent,
                    fold=edge.fold,
                )
            )
        full_edges = first_half + second_half
        total_edges = len(full_edges)

        def make_closed_loop(first: np.ndarray, second: np.ndarray) -> np.ndarray:
            combined = np.vstack([first, second[::-1]])
            deduped = [combined[0]]
            for point in combined[1:]:
                if norm(point - deduped[-1]) > 1e-9:
                    deduped.append(point)
            loop = np.array(deduped, dtype=float)
            if len(loop) > 1 and norm(loop[-1] - loop[0]) < 1e-7:
                loop = loop[:-1]
            return loop

        stitch = make_closed_loop(self.stitch, other.stitch)
        cut = make_closed_loop(self.cut, other.cut)
        outward = 1.0 if signed_area(stitch) > 0.0 else -1.0
        joints: list[JointInfo] = []
        for i in range(total_edges):
            edge = full_edges[i]
            following = full_edges[(i + 1) % total_edges]
            angle = math.degrees(
                math.acos(max(-1.0, min(1.0, dot(edge.end_tangent, following.start_tangent))))
            )
            joints.append(
                JointInfo(
                    index=i,
                    point=edge.end.copy(),
                    kink_deg=angle,
                    smooth=angle < 0.05,
                    from_edge=i,
                    to_edge=(i + 1) % total_edges,
                )
            )
        notches: list[NotchMark] = []
        for notch in self.notches:
            notches.append(
                NotchMark(
                    edge=notch.edge,
                    at=notch.at,
                    distance=notch.distance,
                    point=notch.point.copy(),
                    tangent=notch.tangent.copy(),
                    normal=notch.normal.copy(),
                    allowance=notch.allowance,
                    label=notch.label,
                    edge_letter=edge_letter(notch.edge),
                )
            )
        for notch in self.notches:
            new_edge_index = 2 * edge_count - 1 - notch.edge
            twin_point = np.asarray(notch.point, dtype=float).copy()
            twin_point[coordinate] = 2.0 * position - twin_point[coordinate]
            twin_tangent = -(matrix @ notch.tangent)
            twin_tangent = twin_tangent / norm(twin_tangent)
            notches.append(
                NotchMark(
                    edge=new_edge_index,
                    at=1.0 - notch.at,
                    distance=full_edges[new_edge_index].length - notch.distance,
                    point=twin_point,
                    tangent=twin_tangent,
                    normal=left_normal(twin_tangent) * self.outward_sign,
                    allowance=notch.allowance,
                    label=notch.label,
                    edge_letter=edge_letter(new_edge_index),
                )
            )
        return self._copy(
            closed=True,
            stitch=stitch,
            cut=cut,
            edges=full_edges,
            joints=joints,
            outward_sign=outward,
            notches=notches,
            warnings=list(self.warnings),
        )

    # -------------------------------------------------------------- report

    def summary(self) -> str:
        state = "closed" if self.closed else "open"
        lines = [f"Piece '{self.name}' ({self.label}) - {state}"]
        width, height = self.size
        lines.append(f"  size stitch+cut: {width:.2f} x {height:.2f} mm")
        if self.closed:
            lines.append(f"  stitch area: {self.area / 100.0:.2f} cm^2")
        if self.qty:
            lines.append(f"  quantity: {self.qty}")
        if self.material:
            lines.append(f"  material: {self.material}")
        if self.on_fold:
            lines.append("  cut on fold")
        if self.grainline:
            lines.append(f"  grainline: {self.grainline}")
        if self.note:
            lines.append(f"  note: {self.note}")
        for edge in self.edges:
            lines.append(f"  {edge.describe()}")
        for notch in self.notches:
            lines.append(f"  {notch.describe()}")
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


def _normalize_qty(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("qty must be a positive integer, a string or None")
    if isinstance(value, int):
        if value < 1:
            raise ValueError("qty must be a positive integer")
        return f"Cut {value}x"
    if isinstance(value, str):
        text = value.strip()
        return text or None
    raise ValueError("qty must be a positive integer, a string or None")


def _optional_text(value, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string or None")
    text = value.strip()
    return text or None


def _normalize_grainline(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("vertical", "v"):
        return "vertical"
    if text in ("horizontal", "h"):
        return "horizontal"
    raise ValueError("grainline must be 'vertical', 'horizontal' or None")


class Piece:
    """Closed or open pattern piece described as a chain of points and connections.

    Each connection method adds the next point and specifies how it is joined
    to the previous point (`line_to`, `parabola_to`, `catenary_to`,
    `tangent_arc_to`, `biarc_to`) together with that edge's seam `allowance`.
    Passing `corner_radius` rounds the sharp corner at the target point; the
    outgoing edge (the next connection) is trimmed accordingly. Connections
    also accept `notches` and `fold`, and the piece accepts descriptive
    metadata (`qty`, `on_fold`, `material`, `note`, `grainline`).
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
        qty=None,
        on_fold: bool = False,
        material: str | None = None,
        note: str | None = None,
        grainline: str | None = None,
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
        self.qty = _normalize_qty(qty)
        self.on_fold = bool(on_fold)
        self.material = _optional_text(material, "material")
        self.note = _optional_text(note, "note")
        self.grainline = _normalize_grainline(grainline)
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
        self,
        point,
        *,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        label: str | None = None,
    ) -> "Piece":
        return self._add("line", point, {}, allowance, corner_radius, corner_allowance, label, notches, fold)

    def parabola_to(
        self,
        point,
        *,
        sag,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        label: str | None = None,
    ) -> "Piece":
        sag_value = float(sag)
        if not math.isfinite(sag_value):
            raise ValueError("sag must be a finite number of mm")
        return self._add(
            "parabola", point, {"sag": sag_value}, allowance, corner_radius, corner_allowance, label, notches, fold
        )

    def catenary_to(
        self,
        point,
        *,
        sag,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        label: str | None = None,
    ) -> "Piece":
        sag_value = float(sag)
        if not math.isfinite(sag_value):
            raise ValueError("sag must be a finite number of mm")
        return self._add(
            "catenary", point, {"sag": sag_value}, allowance, corner_radius, corner_allowance, label, notches, fold
        )

    def tangent_arc_to(
        self,
        point,
        *,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        label: str | None = None,
    ) -> "Piece":
        return self._add(
            "tangent_arc", point, {}, allowance, corner_radius, corner_allowance, label, notches, fold
        )

    def biarc_to(
        self,
        point,
        *,
        allowance=0.0,
        split=0.5,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        label: str | None = None,
    ) -> "Piece":
        split_value = float(split)
        if not (0.0 < split_value < 1.0):
            raise ValueError("split must be strictly between 0 and 1")
        return self._add(
            "biarc", point, {"split": split_value}, allowance, corner_radius, corner_allowance, label, notches, fold
        )

    def close(self, *, allowance=0.0, notches=None, fold: bool = False, label: str | None = None) -> "Piece":
        if self._start is None:
            raise ValueError("Call start() before close()")
        if self._closed:
            raise ValueError("The piece is already closed")
        if not self._steps:
            raise ValueError("Add at least one connection before close()")
        return self._add("line", self._start, {}, allowance, None, None, label, notches, fold)

    def _add(
        self, kind, point, params, allowance, corner_radius, corner_allowance, label, notches, fold
    ) -> "Piece":
        if self._start is None:
            raise ValueError("Call start() before adding connections")
        if self._closed:
            raise ValueError("The piece is already closed; no more connections can be added")
        target = as_point(point)
        allowance_value = _check_allowance(allowance)
        corner = _check_corner(corner_radius, corner_allowance)
        notch_list = _normalize_notches(notches)
        fold_flag = bool(fold)
        previous = self._steps[-1].target if self._steps else self._start
        if norm(target - previous) < 1e-9:
            raise ValueError(
                f"Point ({target[0]:g}, {target[1]:g}) repeats the previous point; zero-length edges are not allowed"
            )
        closing = norm(target - self._start) < 1e-7
        if closing:
            if corner is not None:
                raise ValueError(
                    "A rounded corner at the start point must be set with start(..., corner_radius=...), "
                    "not on the closing connection"
                )
            self._steps.append(
                _Step(
                    target=self._start.copy(),
                    kind=kind,
                    params=params,
                    allowance=allowance_value,
                    corner=None,
                    label=label,
                    notches=notch_list,
                    fold=fold_flag,
                )
            )
            self._closed = True
        else:
            self._steps.append(
                _Step(
                    target=target,
                    kind=kind,
                    params=params,
                    allowance=allowance_value,
                    corner=corner,
                    label=label,
                    notches=notch_list,
                    fold=fold_flag,
                )
            )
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
                    elif spec.kind == "catenary":
                        curve = Catenary(p0, p1, spec.params["sag"], self.tolerance)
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
        final_folds: list[bool] = []
        final_notch_specs: list[list[Notch]] = []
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
                    final_folds.append(steps[i].fold)
                    final_notch_specs.append(steps[i].notches)
                elif steps[i].notches:
                    warnings.append(
                        f"edge e{i} was consumed by corner rounding; its notches were dropped"
                    )
            else:
                final_edges.append(curve)
                final_allowances.append(allowance)
                final_labels.append(label)
                final_folds.append(steps[i].fold)
                final_notch_specs.append(steps[i].notches)
            end_vertex = (i + 1) % n_edges if closed else i + 1
            if end_vertex in fillets:
                arc, arc_allowance = fillets[end_vertex]
                final_edges.append(arc)
                final_allowances.append(arc_allowance)
                final_labels.append(None)
                final_folds.append(False)
                final_notch_specs.append([])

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

        # Outward side: automatic for closed loops, chosen side for open pieces.
        if closed:
            outward_sign = 1.0 if signed_area(stitch) > 0.0 else -1.0
        else:
            outward_sign = 1.0 if self.offset_side == "left" else -1.0

        # Evaluate notches on the final edges.
        notches: list[NotchMark] = []
        for edge_index, (curve, specs) in enumerate(zip(final_edges, final_notch_specs)):
            for notch_spec in specs:
                if notch_spec.at is not None:
                    fraction = notch_spec.at
                else:
                    distance = float(notch_spec.distance)
                    if distance > curve.length + 1e-7:
                        raise ValueError(
                            f"notch at {distance:g} mm is outside edge {edge_letter(edge_index)} "
                            f"(length {curve.length:.2f} mm)"
                        )
                    fraction = min(max(distance / curve.length, 0.0), 1.0)
                point, tangent = _locate_on_polyline(curve.points, fraction)
                notches.append(
                    NotchMark(
                        edge=edge_index,
                        at=fraction,
                        distance=fraction * curve.length,
                        point=point,
                        tangent=tangent,
                        normal=left_normal(tangent) * outward_sign,
                        allowance=final_allowances[edge_index],
                        label=notch_spec.label,
                        edge_letter=edge_letter(edge_index),
                    )
                )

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
                start_tangent=curve.start_tangent(),
                end_tangent=curve.end_tangent(),
                fold=final_folds[i],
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
            outward_sign=outward_sign,
            notches=notches,
            qty=self.qty,
            on_fold=self.on_fold,
            material=self.material,
            note=self.note,
            grainline=self.grainline,
        )

    def mirror_join(self, axis: str = "x", at: float = 0.0) -> BuildResult:
        """Build the piece and complete it into a symmetric full piece (see BuildResult.mirror_join)."""
        return self.build().mirror_join(axis=axis, at=at)
