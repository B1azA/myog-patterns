"""Pattern piece builder: chain points with connection types and seam allowances."""

from __future__ import annotations

import copy as _copy
import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from .curves import (
    Biarc,
    Catenary,
    CircularArc,
    Curve,
    Line,
    Parabola,
    PolylineCurve,
    SampledCurve,
    TangentArc,
    arc_from_chord,
    arc_through_points,
    rounded_polyline_curve,
    spline_curve,
    trim_curve,
)
from .fillets import fit_curve_fillet
from .geometry import (
    as_point,
    dot,
    has_self_intersection,
    left_normal,
    norm,
    point_in_polygon,
    polylines_intersect,
    signed_area,
    unit,
    wrap_angle,
)
from .offset import build_cut_polyline, offset_run
from .units import format_area, format_length, to_mm, unit_factor

JoinStyle = Literal["miter", "bevel", "round"]
Side = Literal["left", "right"]
_INTERNAL_SEAM_KINDS = {"line", "polyline", "spline", "arc", "arc3", "parabola", "catenary"}


def _input_point(value) -> np.ndarray:
    """Validate a (x, y) point given in project units and return it in millimetres."""
    return as_point(value) * unit_factor()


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
      distance - position in the current project unit from the start of the edge
                 (stored internally in millimetres)
    """

    at: float | None = None
    distance: float | None = None
    label: str | None = None

    def __post_init__(self) -> None:
        if (self.at is None) == (self.distance is None):
            raise ValueError("Notch needs exactly one of 'at' (fraction 0..1) or 'distance' (length)")
        if self.at is not None:
            value = float(self.at)
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"Notch 'at' must be a fraction between 0 and 1, got {self.at!r}")
            object.__setattr__(self, "at", value)
        if self.distance is not None:
            raw = float(self.distance)
            if not math.isfinite(raw) or raw < 0.0:
                raise ValueError(f"Notch 'distance' must be a non-negative length, got {self.distance!r}")
            object.__setattr__(self, "distance", to_mm(raw))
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


@dataclass(frozen=True)
class Annotation:
    """Free text note placed in piece coordinates (stored in millimetres)."""

    text: str
    point: np.ndarray
    size: float
    rotation: float = 0.0
    anchor: str = "start"
    color: str = "#222222"

    def describe(self) -> str:
        return f"annotation {self.text!r} at ({format_length(float(self.point[0]), 1)}, {format_length(float(self.point[1]), 1)})"


_ANNOTATION_CHAR_WIDTH = 0.62


def annotation_bounds(annotation: Annotation) -> tuple[np.ndarray, np.ndarray]:
    """Conservative bounding box of an annotation in piece coordinates (mm)."""
    width = max(len(annotation.text), 1) * annotation.size * _ANNOTATION_CHAR_WIDTH
    if annotation.anchor == "middle":
        x0, x1 = -0.5 * width, 0.5 * width
    elif annotation.anchor == "end":
        x0, x1 = -width, 0.0
    else:
        x0, x1 = 0.0, width
    y0, y1 = -0.8 * annotation.size, 0.25 * annotation.size
    corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=float)
    angle = math.radians(float(annotation.rotation))
    cosine, sine = math.cos(angle), math.sin(angle)
    rotate = np.array([[cosine, -sine], [sine, cosine]], dtype=float)
    points = np.asarray(annotation.point, dtype=float) + corners @ rotate.T
    return points.min(axis=0), points.max(axis=0)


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
        text = f"notch {self.edge_letter} at {format_length(self.distance, 1)} ({self.at * 100:.0f}%)"
        if self.label:
            text += f" '{self.label}'"
        return text


@dataclass
class Dart:
    """A dart (wedge-shaped tuck) marked inside a piece from an edge to an apex."""

    edge: int
    edge_letter: str
    at: float
    distance: float
    width: float
    depth: float
    point_a: np.ndarray
    point_b: np.ndarray
    center: np.ndarray
    apex: np.ndarray
    label: str | None = None

    @property
    def leg_lengths(self) -> tuple[float, float]:
        """Stitch lengths of the two dart legs (opening end to apex)."""
        return norm(self.apex - self.point_a), norm(self.apex - self.point_b)

    def describe(self) -> str:
        text = (
            f"dart {self.edge_letter} at {format_length(self.distance, 1)}, "
            f"width {format_length(self.width, None)}, depth {format_length(self.depth, 1)}"
        )
        if self.label:
            text += f" '{self.label}'"
        return text


@dataclass
class FoldLine:
    """An internal hem fold line parallel to an edge or run of edges.

    Distances are measured from the stitch line outwards, and the line's
    ``points`` live in piece coordinates (mm).
    """

    distance: float
    points: np.ndarray
    closed: bool = False
    edge: int = 0
    edge_letter: str = ""

    @property
    def length(self) -> float:
        return float(np.sum(np.linalg.norm(np.diff(self.points, axis=0), axis=1))) if len(self.points) > 1 else 0.0

    def describe(self) -> str:
        where = self.edge_letter or edge_letter(self.edge)
        return f"fold line {where} at {format_length(self.distance, 1)} from stitch"


@dataclass
class InternalSeamNotch:
    """A notch mark evaluated on an internal seam line."""

    seam: int
    at: float
    distance: float
    point: np.ndarray
    tangent: np.ndarray
    normal: np.ndarray
    label: str | None = None

    def describe(self) -> str:
        text = f"seam notch at {format_length(self.distance, 1)} ({self.at * 100:.0f}%)"
        if self.label:
            text += f" '{self.label}'"
        return text


@dataclass
class InternalSeam:
    """A sewing/attachment guide curve drawn inside a piece (no cut allowance)."""

    index: int
    kind: str
    label: str | None
    points: np.ndarray
    length: float
    notches: list[InternalSeamNotch] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.label or f"seam {self.index + 1}"

    def describe(self) -> str:
        text = f"internal seam {self.index + 1} [{self.kind}] length {format_length(self.length, 2)}"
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
    folds: tuple[float, ...] = ()
    via: tuple[np.ndarray, ...] = ()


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
    folds: tuple[float, ...] = ()

    @property
    def name(self) -> str:
        return self.label or f"e{self.index}"

    @property
    def letter(self) -> str:
        return edge_letter(self.index)

    def describe(self) -> str:
        parts = [
            f"{self.name} [{self.kind}]",
            f"length {format_length(self.length, 2)}",
            f"allowance {format_length(self.allowance, None)}",
        ]
        if self.kind == "biarc":
            radii = self.info.get("radii", ())
            parts.append("R=" + "/".join(format_length(r, 2) if r is not None else "line" for r in radii))
        elif "radius" in self.info:
            parts.append(f"R={format_length(self.info['radius'], 2)}")
        if "sag" in self.info:
            parts.append(f"sag={format_length(self.info['sag'], None)}")
        if self.fold:
            parts.append("fold")
        if self.folds:
            parts.append("folds " + "+".join(format_length(width, None) for width in self.folds))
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
    quantity: int = 1
    on_fold: bool = False
    material: str | None = None
    note: str | None = None
    grainline: str | None = None
    holes: list["BuildResult"] = field(default_factory=list)
    darts: list[Dart] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    fold_lines: list[FoldLine] = field(default_factory=list)
    internal_seams: list[InternalSeam] = field(default_factory=list)
    miter_unequal_allowances: bool = False

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        parts = [self.stitch, self.cut]
        for annotation in self.annotations:
            low, high = annotation_bounds(annotation)
            parts.extend((low[None, :], high[None, :]))
        all_pts = np.vstack(parts)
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
            value = to_mm(float(distance))
            if not math.isfinite(value) or value < 0.0 or value > info.length + 1e-7:
                raise ValueError(
                    f"Notch distance {distance!r} is outside edge {info.letter} "
                    f"(length {format_length(info.length, 2)})"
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

    # ----------------------------------------------------------------- darts

    def add_dart(
        self,
        edge: int,
        *,
        at: float | None = None,
        distance: float | None = None,
        width: float,
        depth: float | None = None,
        apex=None,
        label: str | None = None,
    ) -> Dart:
        """Add a dart on an edge: a wedge from the edge to an apex inside the piece.

        The opening is centred at `at` (fraction 0..1 of the edge) or `distance`
        (mm from the edge start) and is `width` mm wide along the stitch edge.
        The apex is either `depth` mm perpendicular inside from the edge centre,
        or an explicit `apex=(x, y)` point on the inner side of the edge.
        """
        if not 0 <= int(edge) < len(self.edges):
            raise ValueError(f"Edge index {edge} is out of range (piece has {len(self.edges)} edges)")
        if (at is None) == (distance is None):
            raise ValueError("add_dart() needs exactly one of 'at' (fraction 0..1) or 'distance' (mm)")
        if (depth is None) == (apex is None):
            raise ValueError("add_dart() needs exactly one of 'depth' (mm) or 'apex' (x, y)")
        width_value = to_mm(float(width))
        if not math.isfinite(width_value) or width_value <= 0.0:
            raise ValueError("Dart width must be a positive length")
        if label is not None and not isinstance(label, str):
            raise ValueError("Dart label must be a string or None")
        info = self.edges[int(edge)]
        length = info.length
        if at is not None:
            fraction = float(at)
            if not math.isfinite(fraction) or not 0.0 <= fraction <= 1.0:
                raise ValueError(f"Dart 'at' must be a fraction between 0 and 1, got {at!r}")
            centre_distance = fraction * length
        else:
            centre_distance = to_mm(float(distance))
            if not math.isfinite(centre_distance) or centre_distance < 0.0 or centre_distance > length + 1e-7:
                raise ValueError(
                    f"Dart distance {distance!r} is outside edge {info.letter} "
                    f"(length {format_length(length, 2)})"
                )
            centre_distance = min(max(centre_distance, 0.0), length)
        start_distance = centre_distance - 0.5 * width_value
        end_distance = centre_distance + 0.5 * width_value
        if start_distance < -1e-7 or end_distance > length + 1e-7:
            raise ValueError(
                f"Dart opening ({format_length(width_value, None)} wide) does not fit inside edge "
                f"{info.letter} (length {format_length(length, 2)})"
            )
        start_fraction = min(max(start_distance / length, 0.0), 1.0)
        centre_fraction = min(max(centre_distance / length, 0.0), 1.0)
        end_fraction = min(max(end_distance / length, 0.0), 1.0)
        point_a, _ = _locate_on_polyline(info.points, start_fraction)
        point_b, _ = _locate_on_polyline(info.points, end_fraction)
        center, tangent = _locate_on_polyline(info.points, centre_fraction)
        outward = left_normal(tangent) * self.outward_sign
        inward = -outward
        if depth is not None:
            depth_value = to_mm(float(depth))
            if not math.isfinite(depth_value) or depth_value <= 0.0:
                raise ValueError("Dart depth must be a positive length")
            apex_point = center + inward * depth_value
        else:
            apex_point = _input_point(apex)
            along = float(dot(apex_point - center, inward))
            if along <= 1e-9:
                raise ValueError("Dart apex must lie on the inner side of the edge")
            depth_value = along
        if self.closed and not point_in_polygon(apex_point, self.stitch):
            raise ValueError("Dart apex must lie inside the piece")
        dart = Dart(
            edge=info.index,
            edge_letter=info.letter,
            at=centre_fraction,
            distance=centre_distance,
            width=width_value,
            depth=depth_value,
            point_a=point_a,
            point_b=point_b,
            center=center,
            apex=apex_point,
            label=label,
        )
        self.darts.append(dart)
        return dart

    # ------------------------------------------------------------ annotations

    def add_annotation(
        self,
        text: str,
        at,
        *,
        size: float | None = None,
        rotation: float = 0.0,
        anchor: str = "start",
        color: str = "#222222",
    ) -> Annotation:
        """Add a free single-line text annotation and return it.

        ``at=(x, y)``, explicit ``size`` and ``rotation`` use project units /
        degrees at call time; when ``size`` is omitted it defaults to 4 mm
        (physical).  ``anchor`` is ``"start"``, ``"middle"`` or ``"end"`` and
        follows the usual SVG text-anchor convention at the insertion point.
        """
        if not isinstance(text, str) or not text.strip():
            raise ValueError("annotation text must be a non-empty string")
        clean_text = text.strip()
        if "\n" in clean_text or "\r" in clean_text:
            raise ValueError("annotation text must be a single line")
        point = _input_point(at)
        if size is None:
            size_mm = 4.0
        else:
            if isinstance(size, bool) or not isinstance(size, (int, float)):
                raise ValueError("annotation size must be a positive length")
            raw_size = float(size)
            if not math.isfinite(raw_size) or raw_size <= 0.0:
                raise ValueError("annotation size must be a positive length")
            size_mm = to_mm(raw_size)
        if isinstance(rotation, bool) or not isinstance(rotation, (int, float)):
            raise ValueError("annotation rotation must be a finite number of degrees")
        rotation_value = float(rotation)
        if not math.isfinite(rotation_value):
            raise ValueError("annotation rotation must be a finite number of degrees")
        if anchor not in ("start", "middle", "end"):
            raise ValueError("annotation anchor must be 'start', 'middle' or 'end'")
        if not isinstance(color, str) or not color.strip():
            raise ValueError("annotation color must be a non-empty string")
        annotation = Annotation(
            text=clean_text,
            point=point,
            size=size_mm,
            rotation=rotation_value,
            anchor=anchor,
            color=color,
        )
        self.annotations.append(annotation)
        return annotation

    # ----------------------------------------------------------------- seams

    def edge_length(self, edge: int, start: float = 0.0, end: float = 1.0) -> float:
        """Stitch length of an edge, or of the part between fractions `start` and `end`."""
        from .seams import SeamPart

        return SeamPart(self, edge, start, end).length

    def add_internal_seam_notch(
        self,
        seam: int,
        *,
        at: float | None = None,
        distance: float | None = None,
        label: str | None = None,
    ) -> InternalSeamNotch:
        """Add a notch mark to a built internal seam and return it."""
        if isinstance(seam, bool) or not isinstance(seam, int) or not 0 <= seam < len(self.internal_seams):
            raise ValueError(f"Internal seam index {seam!r} is out of range")
        if (at is None) == (distance is None):
            raise ValueError("add_internal_seam_notch() needs exactly one of 'at' or 'distance'")
        info = self.internal_seams[seam]
        if at is not None:
            fraction = float(at)
            if not math.isfinite(fraction) or not 0.0 <= fraction <= 1.0:
                raise ValueError(f"Notch 'at' must be a fraction between 0 and 1, got {at!r}")
        else:
            value = to_mm(float(distance))
            if not math.isfinite(value) or value < 0.0 or value > info.length + 1e-7:
                raise ValueError(
                    f"notch at {distance!r} is outside internal seam '{info.name}' "
                    f"(length {format_length(info.length, 2)})"
                )
            fraction = min(max(value / info.length, 0.0), 1.0)
        if label is not None and not isinstance(label, str):
            raise ValueError("Notch label must be a string or None")
        point, tangent = _locate_on_polyline(info.points, fraction)
        mark = InternalSeamNotch(
            seam=seam,
            at=fraction,
            distance=fraction * info.length,
            point=point,
            tangent=tangent,
            normal=left_normal(tangent),
            label=label,
        )
        info.notches.append(mark)
        return mark

    def length_between(self, point_a, point_b, edge, *, tolerance: float = 1e-6) -> float:
        """Return the stitch length between two points along one of the outline paths.

        ``point_a`` and ``point_b`` are (x, y) coordinates in millimetres. They
        are projected onto the nearest point of the stitch outline, so sharp
        corners that were replaced by a rounded corner still resolve to the
        adjacent fillet. For an open piece there is one path between the points.
        For a closed piece the two possible paths are distinguished by ``edge``:
        pass the edge index or its letter (``"A"``, ``"B"`` ...); the path that
        runs along that edge is measured.
        """
        if not self.edges:
            raise ValueError("Piece has no edges")
        try:
            target_a = np.asarray(point_a, dtype=float)
            target_b = np.asarray(point_b, dtype=float)
        except (TypeError, ValueError):
            raise ValueError("Points must be (x, y) coordinate pairs") from None
        if target_a.shape != (2,) or target_b.shape != (2,):
            raise ValueError("Points must be (x, y) coordinate pairs")
        if not (np.all(np.isfinite(target_a)) and np.all(np.isfinite(target_b))):
            raise ValueError("Points must have finite coordinates")

        if isinstance(edge, bool):
            raise ValueError("Edge must be an edge index or letter")
        if isinstance(edge, (int, np.integer)):
            edge_index = int(edge)
            if not 0 <= edge_index < len(self.edges):
                raise ValueError(f"Edge index {edge_index} is out of range (piece has {len(self.edges)} edges)")
        elif isinstance(edge, str):
            text = edge.strip()
            if not text:
                raise ValueError("Edge must not be empty")
            if text.isdigit():
                edge_index = int(text)
                if not 0 <= edge_index < len(self.edges):
                    raise ValueError(f"Edge index {edge_index} is out of range (piece has {len(self.edges)} edges)")
            else:
                matches = [item.index for item in self.edges if item.letter.upper() == text.upper()]
                if not matches:
                    letters = ", ".join(item.letter for item in self.edges)
                    raise ValueError(f"Unknown edge {edge!r} (available edges: {letters})")
                edge_index = matches[0]
        else:
            raise ValueError("Edge must be an edge index or letter")

        def project(target: np.ndarray) -> float:
            best_distance = math.inf
            best_s = 0.0
            edge_start = 0.0
            for item in self.edges:
                pts = np.asarray(item.points, dtype=float)
                if len(pts) < 2:
                    edge_start += item.length
                    continue
                segments = pts[1:] - pts[:-1]
                seg_lengths = np.linalg.norm(segments, axis=1)
                polyline_length = float(seg_lengths.sum())
                if polyline_length <= 1e-12:
                    edge_start += item.length
                    continue
                cursor = 0.0
                for seg_index, (segment, seg_length) in enumerate(zip(segments, seg_lengths)):
                    if seg_length > 1e-15:
                        start = pts[seg_index]
                        denom = float(np.dot(segment, segment))
                        t = float(np.dot(target - start, segment) / denom) if denom > 0.0 else 0.0
                        t = min(1.0, max(0.0, t))
                        closest = start + t * segment
                        distance = float(np.linalg.norm(target - closest))
                        if distance < best_distance - 1e-12:
                            best_distance = distance
                            local = cursor + t * float(seg_length)
                            best_s = edge_start + local / polyline_length * item.length
                    cursor += float(seg_length)
                edge_start += item.length
            return best_s

        s_a = project(target_a)
        s_b = project(target_b)

        if not self.closed:
            lo, hi = sorted((s_a, s_b))
            selected = self.edges[edge_index]
            edge_lo = sum(item.length for item in self.edges[:edge_index])
            edge_hi = edge_lo + selected.length
            overlap = max(0.0, min(hi, edge_hi) - max(lo, edge_lo))
            if hi - lo > tolerance and overlap <= tolerance:
                raise ValueError(
                    f"Edge {selected.letter} is not on the path between the two points"
                )
            return float(hi - lo)

        total = float(sum(item.length for item in self.edges))
        if total <= 0.0:
            return 0.0
        # Normalize positions on the closed loop.
        if s_a >= total - tolerance:
            s_a = 0.0
        if s_b >= total - tolerance:
            s_b = 0.0
        if abs(s_a - s_b) <= tolerance:
            return 0.0

        edge_start = sum(item.length for item in self.edges[:edge_index])
        edge_end = edge_start + self.edges[edge_index].length
        # Both points within the selected edge: the direct segment along that
        # edge is the selected path (the other path goes all the way around).
        inside_a = edge_start - tolerance <= s_a <= edge_end + tolerance
        inside_b = edge_start - tolerance <= s_b <= edge_end + tolerance
        if inside_a and inside_b:
            return float(abs(s_b - s_a))

        def overlap_segments(segments: list[tuple[float, float]]) -> float:
            result = 0.0
            for lo, hi in segments:
                if hi > lo:
                    result += max(0.0, min(hi, edge_end) - max(lo, edge_start))
            return result

        if s_a < s_b:
            forward_segments = [(s_a, s_b)]
            forward_length = s_b - s_a
        else:
            forward_segments = [(s_a, total), (0.0, s_b)]
            forward_length = total - s_a + s_b
        if overlap_segments(forward_segments) > tolerance:
            return float(forward_length)
        backward_length = total - forward_length
        if backward_length <= tolerance:
            return 0.0
        return float(backward_length)

    def seam_part(self, edge: int, start: float = 0.0, end: float = 1.0, label: str | None = None):
        """Return a `SeamPart` reference for seam matching and notch suggestions."""
        from .seams import SeamPart

        return SeamPart(self, edge, start, end, label)

    def internal_seam_part(
        self, seam: int, start: float = 0.0, end: float = 1.0, label: str | None = None
    ):
        """Return a `SeamPart` reference to an internal seam line."""
        from .seams import SeamPart

        return SeamPart.from_internal_seam(self, seam, start, end, label)

    def match_seam(
        self,
        edge: int,
        other: "BuildResult",
        other_edge: int,
        *,
        start: float = 0.0,
        end: float = 1.0,
        other_start: float = 0.0,
        other_end: float = 1.0,
        tolerance: float = 0.0,
        warn: bool = True,
        strict: bool = False,
    ):
        """Compare this edge (or its part) with an edge of another piece."""
        from .seams import SeamPart, match_seams

        return match_seams(
            SeamPart(self, edge, start, end),
            SeamPart(other, other_edge, other_start, other_end),
            tolerance=tolerance,
            warn=warn,
            strict=strict,
        )

    # ---------------------------------------------------------- transforms

    def renamed(self, name: str, label: str | None = None) -> "BuildResult":
        """Return a copy of the result with a new name (and optionally a new label)."""
        return self._copy(name=name, label=self.label if label is None else label)

    def _copy(self, **overrides) -> "BuildResult":
        values = dict(
            name=self.name,
            label=self.label,
            closed=self.closed,
            stitch=self.stitch.copy(),
            cut=self.cut.copy(),
            edges=_copy.deepcopy(self.edges),
            joints=_copy.deepcopy(self.joints),
            warnings=list(self.warnings),
            join_style=self.join_style,
            miter_limit=self.miter_limit,
            outward_sign=self.outward_sign,
            notches=_copy.deepcopy(self.notches),
            qty=self.qty,
            quantity=self.quantity,
            on_fold=self.on_fold,
            material=self.material,
            note=self.note,
            grainline=self.grainline,
            holes=_copy.deepcopy(self.holes),
            darts=_copy.deepcopy(self.darts),
            annotations=_copy.deepcopy(self.annotations),
            fold_lines=_copy.deepcopy(self.fold_lines),
            internal_seams=_copy.deepcopy(self.internal_seams),
            miter_unequal_allowances=self.miter_unequal_allowances,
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
                    folds=edge.folds,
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
        new_fold_lines = [
            FoldLine(
                distance=line.distance,
                points=tp(line.points),
                closed=line.closed,
                edge=line.edge,
                edge_letter=line.edge_letter,
            )
            for line in self.fold_lines
        ]
        new_internal_seams = []
        for seam in self.internal_seams:
            seam_notches = []
            for mark in seam.notches:
                tangent = tv(mark.tangent)
                seam_notches.append(
                    InternalSeamNotch(
                        seam=seam.index,
                        at=mark.at,
                        distance=mark.distance,
                        point=tp(mark.point),
                        tangent=tangent,
                        normal=left_normal(tangent),
                        label=mark.label,
                    )
                )
            new_internal_seams.append(
                InternalSeam(
                    index=seam.index,
                    kind=seam.kind,
                    label=seam.label,
                    points=tp(seam.points),
                    length=seam.length,
                    notches=seam_notches,
                )
            )
        new_holes = [hole._transformed(point_fn, linear, name=hole.name) for hole in self.holes]
        new_darts = [
            Dart(
                edge=dart.edge,
                edge_letter=dart.edge_letter,
                at=dart.at,
                distance=dart.distance,
                width=dart.width,
                depth=dart.depth,
                point_a=tp(dart.point_a),
                point_b=tp(dart.point_b),
                center=tp(dart.center),
                apex=tp(dart.apex),
                label=dart.label,
            )
            for dart in self.darts
        ]
        det_sign = 1.0 if float(np.linalg.det(linear)) >= 0.0 else -1.0
        if det_sign > 0.0:
            rotation_delta = math.degrees(math.atan2(float(linear[1, 0]), float(linear[0, 0])))
        else:
            # Mirrored annotations move with the piece but stay readable.
            rotation_delta = 0.0
        new_annotations = [
            Annotation(
                text=annotation.text,
                point=tp(annotation.point),
                size=annotation.size,
                rotation=annotation.rotation + rotation_delta,
                anchor=annotation.anchor,
                color=annotation.color,
            )
            for annotation in self.annotations
        ]
        return self._copy(
            name=self.name if name is None else name,
            stitch=tp(self.stitch),
            cut=tp(self.cut),
            edges=new_edges,
            joints=new_joints,
            outward_sign=new_outward,
            notches=new_notches,
            warnings=list(self.warnings),
            holes=new_holes,
            darts=new_darts,
            annotations=new_annotations,
            fold_lines=new_fold_lines,
            internal_seams=new_internal_seams,
        )

    def translated(self, dx: float, dy: float) -> "BuildResult":
        """Return a copy shifted by (dx, dy) in the project unit."""
        offset = np.array([to_mm(dx), to_mm(dy)], dtype=float)
        return self._transformed(lambda p: p + offset, np.eye(2))

    def rotated(self, angle_deg: float, origin=(0.0, 0.0)) -> "BuildResult":
        """Return a copy rotated by angle_deg around origin (clockwise on an SVG screen)."""
        angle = math.radians(float(angle_deg))
        pivot = _input_point(origin)
        cosine, sine = math.cos(angle), math.sin(angle)
        matrix = np.array([[cosine, -sine], [sine, cosine]], dtype=float)

        def point_fn(p):
            return pivot + (p - pivot) @ matrix.T

        return self._transformed(point_fn, matrix)

    def mirrored(self, axis: str = "x", at: float = 0.0) -> "BuildResult":
        """Return a mirror image. axis='x' flips x (vertical line x=at); axis='y' flips y."""
        if axis not in ("x", "y"):
            raise ValueError("axis must be 'x' or 'y'")
        position = to_mm(float(at))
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
        if self.holes:
            raise ValueError("mirror_join() does not support pieces with holes yet")
        if axis not in ("x", "y"):
            raise ValueError("axis must be 'x' or 'y'")
        position = to_mm(float(at))
        coordinate = 0 if axis == "x" else 1
        tolerance = 1e-5
        if (
            abs(float(self.stitch[0][coordinate]) - position) > tolerance
            or abs(float(self.stitch[-1][coordinate]) - position) > tolerance
        ):
            raise ValueError(
                f"mirror_join(axis={axis!r}, at={at!r}): both ends of the half piece "
                f"must lie on the mirror line ({axis} = {at!r})"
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
                folds=edge.folds,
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
                    folds=edge.folds,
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
        def mirror_point(point: np.ndarray) -> np.ndarray:
            out = np.asarray(point, dtype=float).copy()
            out[coordinate] = 2.0 * position - out[coordinate]
            return out

        darts: list[Dart] = [
            Dart(
                edge=dart.edge,
                edge_letter=edge_letter(dart.edge),
                at=dart.at,
                distance=dart.distance,
                width=dart.width,
                depth=dart.depth,
                point_a=dart.point_a.copy(),
                point_b=dart.point_b.copy(),
                center=dart.center.copy(),
                apex=dart.apex.copy(),
                label=dart.label,
            )
            for dart in self.darts
        ]
        for dart in self.darts:
            new_edge_index = 2 * edge_count - 1 - dart.edge
            darts.append(
                Dart(
                    edge=new_edge_index,
                    edge_letter=edge_letter(new_edge_index),
                    at=1.0 - dart.at,
                    distance=full_edges[new_edge_index].length - dart.distance,
                    width=dart.width,
                    depth=dart.depth,
                    point_a=mirror_point(dart.point_b),
                    point_b=mirror_point(dart.point_a),
                    center=mirror_point(dart.center),
                    apex=mirror_point(dart.apex),
                    label=dart.label,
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
            darts=darts,
            warnings=list(self.warnings),
            fold_lines=_copy.deepcopy(self.fold_lines) + _copy.deepcopy(other.fold_lines),
            internal_seams=_combine_internal_seams(self.internal_seams, other.internal_seams),
        )

    # -------------------------------------------------------------- report

    def summary(self) -> str:
        state = "closed" if self.closed else "open"
        lines = [f"Piece '{self.name}' ({self.label}) - {state}"]
        width, height = self.size
        lines.append(
            f"  size stitch+cut: {format_length(width, 2)} x {format_length(height, 2)}"
        )
        if self.closed:
            lines.append(f"  stitch area: {format_area(self.area, 2)}")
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
        for hole in self.holes:
            hole_width, hole_height = hole.size
            lines.append(
                f"  hole '{hole.label}': {format_length(hole_width, 2)} x {format_length(hole_height, 2)}, "
                f"{len(hole.edges)} edges"
            )
            for edge in hole.edges:
                lines.append(f"    {edge.describe()}")
            for notch in hole.notches:
                lines.append(f"    {notch.describe()}")
        for dart in self.darts:
            lines.append(f"  {dart.describe()}")
        for fold_line in self.fold_lines:
            lines.append(f"  {fold_line.describe()}")
        for seam in self.internal_seams:
            lines.append(f"  {seam.describe()}")
            for mark in seam.notches:
                lines.append(f"    {mark.describe()}")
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
    number = to_mm(float(radius))
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError(f"corner_radius must be a positive length, got {radius!r}")
    if allowance is None:
        return _CornerSpec(radius=number, allowance=None)
    return _CornerSpec(
        radius=number, allowance=_check_allowance(to_mm(float(allowance)), "corner_allowance")
    )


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


def _check_quantity(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("quantity must be a positive integer")
    return value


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


def _normalize_folds(value) -> tuple[float, ...]:
    if value is None:
        return ()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        items = [value]
    else:
        try:
            items = list(value)
        except TypeError:
            raise ValueError("folds must be a sequence of positive fold widths") from None
    widths: list[float] = []
    for index, item in enumerate(items):
        if isinstance(item, bool):
            raise ValueError(f"fold width at index {index} must be a finite positive length, got {item!r}")
        try:
            number = to_mm(float(item))
        except (TypeError, ValueError):
            raise ValueError(
                f"fold width at index {index} must be a finite positive length, got {item!r}"
            ) from None
        if not math.isfinite(number) or number <= 0.0:
            raise ValueError(f"fold width at index {index} must be a finite positive length, got {item!r}")
        widths.append(number)
    return tuple(widths)


def _fold_line_distances(folds: tuple[float, ...]) -> list[float]:
    """Distance from the stitch line for each internal fold crease."""
    if len(folds) < 2:
        return []
    return [float(sum(folds[index:])) for index in range(1, len(folds))]


def _contiguous_edge_runs(indices: set[int], count: int, closed: bool) -> list[list[int]]:
    if not indices:
        return []
    if closed:
        if len(indices) == count:
            return [list(range(count))]
        starts = [index for index in sorted(indices) if (index - 1) % count not in indices]
        runs: list[list[int]] = []
        visited: set[int] = set()
        for start in starts:
            run: list[int] = []
            index = start
            while index in indices and index not in visited:
                run.append(index)
                visited.add(index)
                index = (index + 1) % count
            if run:
                runs.append(run)
        for start in sorted(indices):
            if start in visited:
                continue
            run = []
            index = start
            while index in indices and index not in visited:
                run.append(index)
                visited.add(index)
                index = (index + 1) % count
            if run:
                runs.append(run)
        return runs
    runs = []
    current: list[int] = []
    for index in range(count):
        if index in indices:
            current.append(index)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs


def _build_fold_lines(
    edges: list[Curve],
    edge_folds: list[tuple[float, ...]],
    outward_sign: float,
    closed: bool,
    join_style: str,
    miter_limit: float,
    tolerance: float,
) -> list[FoldLine]:
    count = len(edges)
    layers: dict[float, dict[int, float]] = {}
    for index, folds in enumerate(edge_folds):
        for distance in _fold_line_distances(folds):
            key = round(float(distance), 6)
            layers.setdefault(key, {})[index] = float(distance)
    if not layers:
        return []
    lines: list[FoldLine] = []
    for key in sorted(layers.keys(), reverse=True):
        layer = layers[key]
        runs = _contiguous_edge_runs(set(layer.keys()), count, closed)
        for run_indices in runs:
            closed_run = bool(closed and len(run_indices) == count)
            distance = layer[run_indices[0]]
            run_edges = [edges[index] for index in run_indices]
            try:
                points = offset_run(
                    run_edges,
                    distance,
                    outward_sign,
                    closed=closed_run,
                    join_style=join_style,
                    miter_limit=miter_limit,
                    tolerance=tolerance,
                )
            except ValueError as exc:
                letter = edge_letter(run_indices[0])
                raise ValueError(
                    f"fold line on edge {letter} at {format_length(distance, 2)} from stitch: {exc}"
                ) from exc
            lines.append(
                FoldLine(
                    distance=distance,
                    points=points,
                    closed=closed_run,
                    edge=run_indices[0],
                    edge_letter=edge_letter(run_indices[0]),
                )
            )
    return lines


def _combine_internal_seams(
    first: list[InternalSeam], second: list[InternalSeam]
) -> list[InternalSeam]:
    combined: list[InternalSeam] = []
    for seam in [*_copy.deepcopy(first), *_copy.deepcopy(second)]:
        new_index = len(combined)
        notches = [
            InternalSeamNotch(
                seam=new_index,
                at=mark.at,
                distance=mark.distance,
                point=mark.point.copy(),
                tangent=mark.tangent.copy(),
                normal=mark.normal.copy(),
                label=mark.label,
            )
            for mark in seam.notches
        ]
        combined.append(
            InternalSeam(
                index=new_index,
                kind=seam.kind,
                label=seam.label,
                points=seam.points.copy(),
                length=seam.length,
                notches=notches,
            )
        )
    return combined


def _build_internal_seams(specs: list[dict[str, Any]], tolerance: float) -> list[InternalSeam]:
    result: list[InternalSeam] = []
    for index, spec in enumerate(specs):
        kind = spec["kind"]
        nodes = [np.asarray(node, dtype=float).copy() for node in spec["nodes"]]
        params = spec.get("params", {})
        label = spec.get("label")
        try:
            if kind == "line":
                curve: Curve = Line(nodes[0], nodes[1])
            elif kind == "polyline":
                curve = rounded_polyline_curve(
                    nodes, bend_radius=float(params.get("bend_radius", 0.0)), tol=tolerance
                )
            elif kind == "spline":
                curve = spline_curve(nodes, tension=float(params.get("tension", 0.5)), tol=tolerance)
            elif kind == "parabola":
                curve = Parabola(nodes[0], nodes[1], float(params["sag"]), tolerance)
            elif kind == "catenary":
                curve = Catenary(nodes[0], nodes[1], float(params["sag"]), tolerance)
            elif kind == "arc":
                curve = arc_from_chord(
                    nodes[0],
                    nodes[1],
                    params.get("radius"),
                    side=params.get("side", "left"),
                    large_arc=bool(params.get("large_arc", False)),
                    tol=tolerance,
                )
            elif kind == "arc3":
                curve = arc_through_points(nodes, tolerance)
            else:
                raise ValueError(f"unknown internal seam kind {kind!r}")
        except ValueError as exc:
            raise ValueError(f"internal seam {index + 1} ({kind}): {exc}") from exc
        points = np.asarray(curve.points, dtype=float).copy()
        length = float(curve.length)
        if len(points) < 2 or length < 1e-9:
            raise ValueError(f"internal seam {index + 1} ({kind}) has zero length")
        marks: list[InternalSeamNotch] = []
        for notch in spec.get("notches", []):
            if notch.at is not None:
                fraction = float(notch.at)
            else:
                distance_value = float(notch.distance)
                if distance_value > length + 1e-7:
                    raise ValueError(
                        f"notch at {format_length(distance_value, 2)} is outside internal seam "
                        f"{index + 1} (length {format_length(length, 2)})"
                    )
                fraction = min(max(distance_value / length, 0.0), 1.0)
            point, tangent = _locate_on_polyline(points, fraction)
            marks.append(
                InternalSeamNotch(
                    seam=index,
                    at=fraction,
                    distance=fraction * length,
                    point=point,
                    tangent=tangent,
                    normal=left_normal(tangent),
                    label=notch.label,
                )
            )
        result.append(
            InternalSeam(
                index=index,
                kind=kind,
                label=label,
                points=points,
                length=length,
                notches=marks,
            )
        )
    return result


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
        miter_unequal_allowances: bool = False,
        qty=None,
        quantity: int | None = None,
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
        self.miter_unequal_allowances = bool(miter_unequal_allowances)
        self.qty = _normalize_qty(qty)
        if quantity is None:
            self.quantity = qty if isinstance(qty, int) and not isinstance(qty, bool) else 1
        else:
            self.quantity = _check_quantity(quantity)
        if self.qty is None and self.quantity > 1:
            self.qty = f"Cut {self.quantity}x"
        self.on_fold = bool(on_fold)
        self.material = _optional_text(material, "material")
        self.note = _optional_text(note, "note")
        self.grainline = _normalize_grainline(grainline)
        self._start: np.ndarray | None = None
        self._start_corner: _CornerSpec | None = None
        self._steps: list[_Step] = []
        self._closed = False
        self._holes: list[dict[str, Any]] = []
        self._internal_seams: list[dict[str, Any]] = []

    # ----------------------------------------------------------- serialization

    def to_spec(self) -> dict[str, Any]:
        """Return a versioned, JSON-serializable builder specification (canonical mm)."""
        from .spec import piece_to_spec

        return piece_to_spec(self)

    @classmethod
    def from_spec(cls, spec: dict[str, Any]) -> "Piece":
        """Rebuild a Piece builder from a versioned spec (see `build_from_spec`)."""
        from .spec import piece_from_spec

        return piece_from_spec(spec)

    # ------------------------------------------------------------------ builder

    def add_hole(
        self,
        contour,
        *,
        allowance=None,
        label: str | None = None,
        join_style: str | None = None,
        miter_limit: float | None = None,
    ) -> "Piece":
        """Add a closed hole or window contour inside a closed piece.

        `contour` is either a closed `Piece` (so the hole can use corner
        radii, curves, its own per-edge allowances and notches) or a sequence
        of `(x, y)` points for a straight-sided polygon. The cut line of every
        hole is offset **inward** (into the hole) by its seam allowance.
        Optional `allowance` overrides the allowance of all hole edges;
        `label` names the hole; `join_style` and `miter_limit` override the
        contour's join settings for the hole cut line.
        """
        allowance_value = None if allowance is None else _check_allowance(to_mm(allowance))
        if label is not None and not isinstance(label, str):
            raise ValueError("Hole label must be a string or None")
        if join_style is not None and join_style not in ("miter", "bevel", "round"):
            raise ValueError("join_style must be 'miter', 'bevel' or 'round'")
        miter_limit_value = None
        if miter_limit is not None:
            miter_limit_value = float(miter_limit)
            if not math.isfinite(miter_limit_value) or miter_limit_value <= 1.0:
                raise ValueError("miter_limit must be a finite number greater than 1")
        if isinstance(contour, Piece):
            if not contour._closed:
                raise ValueError(
                    "add_hole(): the hole contour must be a closed Piece "
                    "(add close() or return to its start point)"
                )
            if contour._holes:
                raise ValueError("add_hole(): holes cannot contain other holes")
            contour_piece = contour
        else:
            try:
                raw_points = list(contour)
            except TypeError:
                raise ValueError(
                    "add_hole() expects a closed Piece or a sequence of (x, y) points"
                ) from None
            unit_points = [as_point(point) for point in raw_points]
            points = [point * unit_factor() for point in unit_points]
            if len(points) >= 2 and norm(points[0] - points[-1]) < 1e-7:
                points = points[:-1]
                unit_points = unit_points[:-1]
            if len(points) < 3:
                raise ValueError("add_hole(): a hole polygon needs at least three distinct points")
            hole_index = len(self._holes) + 1
            hole_name = label or f"{self.name}_hole{hole_index}"
            contour_piece = Piece(
                hole_name,
                label=hole_name,
                join_style=join_style or self.join_style,
                miter_limit=miter_limit_value if miter_limit_value is not None else self.miter_limit,
                tolerance=self.tolerance,
                miter_unequal_allowances=self.miter_unequal_allowances,
            )
            raw_allowance = float(allowance) if allowance is not None else 0.0
            contour_piece.start(unit_points[0])
            for point in unit_points[1:]:
                contour_piece.line_to(point, allowance=raw_allowance)
            contour_piece.close(allowance=raw_allowance)
        self._holes.append(
            {
                "contour": contour_piece,
                "allowance": allowance_value,
                "label": label,
                "join_style": join_style,
                "miter_limit": miter_limit_value,
            }
        )
        return self

    def add_internal_seam(
        self,
        points,
        *,
        kind: str = "line",
        label: str | None = None,
        notches=None,
        bend_radius=0.0,
        tension: float = 0.5,
        sag=None,
        radius=None,
        side: str = "left",
        large_arc: bool = False,
    ) -> int:
        """Add an internal sewing/attachment guide curve inside the piece.

        Points are given in project units. `kind` is one of `line`, `polyline`,
        `spline`, `arc`, `arc3`, `parabola`, `catenary`; the curve carries no
        cut allowance. Returns the index of the new seam.
        """
        if kind not in _INTERNAL_SEAM_KINDS:
            raise ValueError(
                "internal seam kind must be one of " + ", ".join(sorted(_INTERNAL_SEAM_KINDS))
            )
        try:
            raw_points = list(points)
        except TypeError:
            raise ValueError("internal seam points must be a sequence of (x, y) points") from None
        nodes = [_input_point(point) for point in raw_points]
        if len(nodes) < 2:
            raise ValueError("internal seam needs at least two points")
        required = {"line": 2, "arc": 2, "parabola": 2, "catenary": 2, "arc3": 3}
        if kind in required and len(nodes) != required[kind]:
            raise ValueError(f"internal seam kind {kind!r} needs exactly {required[kind]} points")
        params: dict[str, Any] = {}
        if kind == "polyline":
            value = to_mm(float(bend_radius))
            if not math.isfinite(value) or value < 0.0:
                raise ValueError("polyline bend radius must be a non-negative finite length")
            params["bend_radius"] = value
        elif kind == "spline":
            value = float(tension)
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError("spline tension must be between 0 and 1")
            params["tension"] = value
        elif kind in ("parabola", "catenary"):
            if sag is None:
                raise ValueError(f"{kind} internal seam requires sag")
            value = to_mm(float(sag))
            if not math.isfinite(value):
                raise ValueError("internal seam sag must be a finite length")
            params["sag"] = value
        elif kind == "arc":
            if radius is not None:
                value = to_mm(float(radius))
                if not math.isfinite(value) or value <= 0.0:
                    raise ValueError("arc radius must be a positive length")
                params["radius"] = value
            else:
                params["radius"] = None
            if side not in ("left", "right"):
                raise ValueError("arc side must be 'left' or 'right'")
            if not isinstance(large_arc, bool):
                raise ValueError("large_arc must be True or False")
            params["side"] = side
            params["large_arc"] = large_arc
        if label is not None and not isinstance(label, str):
            raise ValueError("internal seam label must be a string or None")
        clean_label = label.strip() if isinstance(label, str) and label.strip() else None
        notch_list = _normalize_notches(notches)
        # Reject consecutive duplicate nodes early (curves need non-zero segments).
        for a, b in zip(nodes, nodes[1:]):
            if norm(b - a) < 1e-9:
                raise ValueError("internal seam points must not repeat consecutively")
        self._internal_seams.append(
            {
                "kind": kind,
                "label": clean_label,
                "nodes": tuple(node.copy() for node in nodes),
                "params": params,
                "notches": notch_list,
            }
        )
        return len(self._internal_seams) - 1

    def start(self, point, *, corner_radius=None, corner_allowance=None) -> "Piece":
        if self._start is not None:
            raise ValueError("start() has already been called")
        self._start = _input_point(point)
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
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        return self._add("line", point, {}, allowance, corner_radius, corner_allowance, label, notches, fold, folds)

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
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        sag_value = to_mm(float(sag))
        if not math.isfinite(sag_value):
            raise ValueError("sag must be a finite length")
        return self._add(
            "parabola", point, {"sag": sag_value}, allowance, corner_radius, corner_allowance, label, notches, fold, folds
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
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        sag_value = to_mm(float(sag))
        if not math.isfinite(sag_value):
            raise ValueError("sag must be a finite length")
        return self._add(
            "catenary", point, {"sag": sag_value}, allowance, corner_radius, corner_allowance, label, notches, fold, folds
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
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        return self._add(
            "tangent_arc", point, {}, allowance, corner_radius, corner_allowance, label, notches, fold, folds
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
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        split_value = float(split)
        if not (0.0 < split_value < 1.0):
            raise ValueError("split must be strictly between 0 and 1")
        return self._add(
            "biarc", point, {"split": split_value}, allowance, corner_radius, corner_allowance, label, notches, fold, folds
        )

    def arc_to(
        self,
        point,
        *,
        radius=None,
        side: str = "left",
        large_arc: bool = False,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        """Add a circular arc with optional radius (auto = half the chord length)."""
        if side not in ("left", "right"):
            raise ValueError("arc side must be 'left' or 'right'")
        if not isinstance(large_arc, bool):
            raise ValueError("large_arc must be True or False")
        radius_value = None
        if radius is not None:
            if isinstance(radius, bool) or not isinstance(radius, (int, float)):
                raise ValueError("Arc radius must be a finite number")
            radius_value = to_mm(float(radius))
            if not math.isfinite(radius_value) or radius_value <= 0.0:
                raise ValueError("Arc radius must be a positive number")
        return self._add(
            "arc",
            point,
            {"radius": radius_value, "side": side, "large_arc": large_arc},
            allowance,
            corner_radius,
            corner_allowance,
            label,
            notches,
            fold,
            folds,
        )

    def polyline_to(
        self,
        points,
        *,
        bend_radius=0.0,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        """Add a multi-segment straight edge through all points, optionally rounding internal bends."""
        raw_points = list(points)
        if not raw_points:
            raise ValueError("polyline_to() needs at least one point")
        if isinstance(bend_radius, bool) or not isinstance(bend_radius, (int, float)):
            raise ValueError("bend_radius must be a finite non-negative number")
        bend_value = to_mm(float(bend_radius))
        if not math.isfinite(bend_value) or bend_value < 0.0:
            raise ValueError("bend_radius must be a finite non-negative number")
        targets = [_input_point(item) for item in raw_points]
        return self._add(
            "polyline",
            targets[-1],
            {"bend_radius": bend_value},
            allowance,
            corner_radius,
            corner_allowance,
            label,
            notches,
            fold,
            folds,
            target_is_mm=True,
            via=targets[:-1],
        )

    def spline_to(
        self,
        points,
        *,
        tension: float = 0.5,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        """Add a smooth Catmull-Rom spline through all points."""
        raw_points = list(points)
        if not raw_points:
            raise ValueError("spline_to() needs at least one point")
        if isinstance(tension, bool) or not isinstance(tension, (int, float)):
            raise ValueError("Spline tension must be a number between 0 and 1")
        tension_value = float(tension)
        if not math.isfinite(tension_value) or not 0.0 <= tension_value <= 1.0:
            raise ValueError("Spline tension must be between 0 and 1")
        targets = [_input_point(item) for item in raw_points]
        return self._add(
            "spline",
            targets[-1],
            {"tension": tension_value},
            allowance,
            corner_radius,
            corner_allowance,
            label,
            notches,
            fold,
            folds,
            target_is_mm=True,
            via=targets[:-1],
        )

    def arc3_to(
        self,
        middle,
        end,
        *,
        allowance=0.0,
        corner_radius=None,
        corner_allowance=None,
        notches=None,
        fold: bool = False,
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        """Add a circular arc passing through start -> middle -> end."""
        mid_point = _input_point(middle)
        end_point = _input_point(end)
        return self._add(
            "arc3",
            end_point,
            {},
            allowance,
            corner_radius,
            corner_allowance,
            label,
            notches,
            fold,
            folds,
            target_is_mm=True,
            via=[mid_point],
        )

    def close(
        self,
        *,
        allowance=0.0,
        notches=None,
        fold: bool = False,
        folds=None,
        label: str | None = None,
    ) -> "Piece":
        if self._start is None:
            raise ValueError("Call start() before close()")
        if self._closed:
            raise ValueError("The piece is already closed")
        if not self._steps:
            raise ValueError("Add at least one connection before close()")
        return self._add(
            "line", self._start.copy(), {}, allowance, None, None, label, notches, fold, folds, target_is_mm=True
        )

    def _add(
        self,
        kind,
        point,
        params,
        allowance,
        corner_radius,
        corner_allowance,
        label,
        notches,
        fold,
        folds=None,
        *,
        target_is_mm: bool = False,
        via=None,
    ) -> "Piece":
        if self._start is None:
            raise ValueError("Call start() before adding connections")
        if self._closed:
            raise ValueError("The piece is already closed; no more connections can be added")
        target = np.asarray(point, dtype=float).copy() if target_is_mm else _input_point(point)
        via_points = [np.asarray(item, dtype=float).copy() for item in (via or [])]
        allowance_value = _check_allowance(to_mm(allowance))
        folds_value = _normalize_folds(folds)
        if folds_value:
            total_folds = float(sum(folds_value))
            if allowance_value <= 1e-12:
                allowance_value = total_folds
            elif abs(allowance_value - total_folds) > 1e-6:
                raise ValueError(
                    "allowance must equal the sum of fold widths "
                    f"({format_length(total_folds, None)}); got {format_length(allowance_value, None)}"
                )
        corner = _check_corner(corner_radius, corner_allowance)
        notch_list = _normalize_notches(notches)
        fold_flag = bool(fold)
        previous = self._steps[-1].target if self._steps else self._start
        previous_check = previous
        for next_point in [*via_points, target]:
            if norm(next_point - previous_check) < 1e-9:
                raise ValueError(
                    f"Point ({next_point[0]:g}, {next_point[1]:g}) repeats the previous point; "
                    "zero-length edges are not allowed"
                )
            previous_check = next_point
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
                    folds=folds_value,
                    via=tuple(via_points),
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
                    folds=folds_value,
                    via=tuple(via_points),
                )
            )
        return self

    # -------------------------------------------------------------------- build

    def build(self) -> BuildResult:
        return self._build_result()

    def _build_result(
        self,
        *,
        inward: bool = False,
        allowance_override=None,
        label_override: str | None = None,
        name_override: str | None = None,
        join_style_override: str | None = None,
        miter_limit_override: float | None = None,
    ) -> BuildResult:
        if self._start is None:
            raise ValueError("Piece has no start point; call start() first")
        if not self._steps:
            raise ValueError("Piece has no connections; add at least one connection")
        if inward and self._holes:
            raise ValueError("add_hole(): holes cannot contain other holes")
        allowance_override_value = (
            None if allowance_override is None else _check_allowance(allowance_override)
        )
        join_style_value = join_style_override or self.join_style
        if join_style_value not in ("miter", "bevel", "round"):
            raise ValueError("join_style must be 'miter', 'bevel' or 'round'")
        miter_limit_value = (
            self.miter_limit if miter_limit_override is None else float(miter_limit_override)
        )
        if not math.isfinite(miter_limit_value) or miter_limit_value <= 1.0:
            raise ValueError("miter_limit must be a finite number greater than 1")
        result_name = name_override if name_override is not None else self.name
        result_label = label_override if label_override is not None else self.label
        steps = self._steps
        n_edges = len(steps)
        closed = self._closed
        if inward and not closed:
            raise ValueError("hole contour must be closed")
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
                    elif spec.kind == "arc":
                        curve = arc_from_chord(
                            p0,
                            p1,
                            spec.params.get("radius"),
                            side=spec.params.get("side", "left"),
                            large_arc=bool(spec.params.get("large_arc", False)),
                            tol=self.tolerance,
                        )
                    elif spec.kind == "polyline":
                        waypoints = [p0, *spec.via, p1]
                        curve = rounded_polyline_curve(
                            waypoints,
                            bend_radius=float(spec.params.get("bend_radius", 0.0)),
                            tol=self.tolerance,
                        )
                    elif spec.kind == "spline":
                        waypoints = [p0, *spec.via, p1]
                        curve = spline_curve(
                            waypoints,
                            tension=float(spec.params.get("tension", 0.5)),
                            tol=self.tolerance,
                        )
                    elif spec.kind == "arc3":
                        if len(spec.via) != 1:
                            raise ValueError("arc3 needs exactly one intermediate point")
                        curve = arc_through_points([p0, spec.via[0], p1], self.tolerance)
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
            u_in = curve_in.end_tangent()
            u_out = curve_out.start_tangent()
            ray_back = -u_in
            cos_theta = max(-1.0, min(1.0, dot(ray_back, u_out)))
            theta = math.acos(cos_theta)
            if theta > math.pi - 1e-4:
                warnings.append(f"corner at p{j} is straight; corner_radius {spec.radius:g} mm ignored")
                continue
            if theta < 1e-4:
                raise ValueError(f"corner at p{j} is too sharp to round (interior angle {math.degrees(theta):.2f} deg)")
            radius = spec.radius
            if curve_in.kind == "line" and curve_out.kind == "line":
                # Exact closed-form fillet between two straight lines.
                assert isinstance(curve_in, Line) and isinstance(curve_out, Line)
                dir_in = curve_in._dir
                dir_out = curve_out._dir
                trim = radius / math.tan(0.5 * theta)
                trim_in = trim
                trim_out = trim
                corner_point = vertex(j)
                bisector = unit(ray_back + dir_out, "corner bisector")
                center = corner_point + bisector * (radius / math.sin(0.5 * theta))
                t1 = corner_point - dir_in * trim
                t2 = corner_point + dir_out * trim
                a1 = math.atan2(t1[1] - center[1], t1[0] - center[0])
                a2 = math.atan2(t2[1] - center[1], t2[0] - center[0])
                sweep = wrap_angle(a2 - a1)
                arc = CircularArc(center, radius, a1, sweep, self.tolerance, kind="fillet_arc")
            else:
                # Numerical fillet for line-curve and curve-curve corners.
                try:
                    arc, trim_in, trim_out = fit_curve_fillet(
                        curve_in, curve_out, radius, self.tolerance
                    )
                except ValueError as exc:
                    raise ValueError(
                        f"corner_radius at vertex p{j} between e{incoming} ({curve_in.kind}) "
                        f"and e{outgoing} ({curve_out.kind}): {exc}"
                    ) from exc
            trims_end[incoming] += trim_in
            trims_start[outgoing] += trim_out
            if allowance_override_value is not None:
                fillet_allowance = allowance_override_value
            elif spec.allowance is not None:
                fillet_allowance = spec.allowance
            else:
                fillet_allowance = steps[incoming].allowance
            fillets[j] = (arc, fillet_allowance)

        for i in range(n_edges):
            total_trim = trims_start[i] + trims_end[i]
            if total_trim > 0.0 and total_trim > raw[i].length + 1e-7:
                raise ValueError(
                    f"corner_radius too large: edge e{i} is {raw[i].length:.2f} mm long but corner rounding "
                    f"needs {total_trim:.2f} mm in total; reduce the corner radius"
                )

        # Assemble final edges (trimmed curves with fillet arcs inserted).
        final_edges: list[Curve] = []
        final_allowances: list[float] = []
        final_labels: list[str | None] = []
        final_folds: list[bool] = []
        final_hem_folds: list[tuple[float, ...]] = []
        final_notch_specs: list[list[Notch]] = []
        for i in range(n_edges):
            curve = raw[i]
            allowance = (
                allowance_override_value if allowance_override_value is not None else steps[i].allowance
            )
            label = steps[i].label
            incoming_folds = steps[i].folds
            if allowance_override_value is not None:
                edge_folds = incoming_folds
            else:
                edge_folds = incoming_folds
            kept = False
            if trims_start[i] > 1e-12 or trims_end[i] > 1e-12:
                trimmed = trim_curve(curve, trims_start[i], trims_end[i], self.tolerance)
                if trimmed is not None:
                    final_edges.append(trimmed)
                    final_allowances.append(allowance)
                    final_labels.append(label)
                    final_folds.append(steps[i].fold)
                    final_hem_folds.append(edge_folds)
                    final_notch_specs.append(steps[i].notches)
                    kept = True
                elif steps[i].notches:
                    warnings.append(
                        f"edge e{i} was consumed by corner rounding; its notches were dropped"
                    )
            else:
                final_edges.append(curve)
                final_allowances.append(allowance)
                final_labels.append(label)
                final_folds.append(steps[i].fold)
                final_hem_folds.append(edge_folds)
                final_notch_specs.append(steps[i].notches)
                kept = True
            end_vertex = (i + 1) % n_edges if closed else i + 1
            if end_vertex in fillets:
                arc, arc_allowance = fillets[end_vertex]
                final_edges.append(arc)
                final_allowances.append(arc_allowance)
                final_labels.append(None)
                final_folds.append(False)
                arc_folds: tuple[float, ...] = ()
                if kept and incoming_folds and abs(arc_allowance - float(sum(incoming_folds))) <= 1e-6:
                    arc_folds = incoming_folds
                final_hem_folds.append(arc_folds)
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
        # Holes (inward=True) are offset in the opposite direction (into the hole).
        if closed:
            base_sign = 1.0 if signed_area(stitch) > 0.0 else -1.0
            outward_sign = -base_sign if inward else base_sign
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
            join_style=join_style_value,
            miter_limit=miter_limit_value,
            tolerance=self.tolerance,
            inward=inward,
            miter_unequal=self.miter_unequal_allowances,
        )
        warnings.extend(cut_warnings)
        if closed and has_self_intersection(cut, closed=True):
            warnings.append("cut line self-intersects; check seam allowances at concave corners")

        for index, folds in enumerate(final_hem_folds):
            if folds:
                expected = float(sum(folds))
                if abs(final_allowances[index] - expected) > 1e-5:
                    raise ValueError(
                        f"e{index}: allowance ({format_length(final_allowances[index], None)}) must equal "
                        f"the sum of fold widths ({format_length(expected, None)})"
                    )
        fold_lines = _build_fold_lines(
            final_edges,
            final_hem_folds,
            outward_sign,
            closed,
            join_style_value,
            miter_limit_value,
            self.tolerance,
        )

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
                folds=final_hem_folds[i],
            )
            for i, curve in enumerate(final_edges)
        ]
        # Holes / windows: closed inner contours offset inward.
        hole_results: list[BuildResult] = []
        if not inward and self._holes:
            if not closed:
                raise ValueError("add_hole() is only supported on closed pieces")
            for hole_spec in self._holes:
                contour_piece: Piece = hole_spec["contour"]
                hole_label = hole_spec["label"]
                hole_name = hole_label or contour_piece.name
                hole_result = contour_piece._build_result(
                    inward=True,
                    allowance_override=hole_spec["allowance"],
                    label_override=hole_label,
                    name_override=hole_name,
                    join_style_override=hole_spec["join_style"],
                    miter_limit_override=hole_spec["miter_limit"],
                )
                if polylines_intersect(stitch, hole_result.stitch, closed_a=True, closed_b=True):
                    raise ValueError(
                        f"hole '{hole_result.label}' crosses or touches the piece outline"
                    )
                if not point_in_polygon(hole_result.stitch[0], stitch):
                    raise ValueError(f"hole '{hole_result.label}' is not inside the piece")
                for other in hole_results:
                    if (
                        polylines_intersect(hole_result.stitch, other.stitch, True, True)
                        or point_in_polygon(hole_result.stitch[0], other.stitch)
                        or point_in_polygon(other.stitch[0], hole_result.stitch)
                    ):
                        raise ValueError(
                            f"holes '{other.label}' and '{hole_result.label}' overlap or are nested"
                        )
                hole_results.append(hole_result)
                warnings.extend(f"hole '{hole_result.label}': {w}" for w in hole_result.warnings)

        internal_seams = _build_internal_seams(self._internal_seams, self.tolerance)
        return BuildResult(
            name=result_name,
            label=result_label,
            closed=closed,
            stitch=stitch,
            cut=cut,
            edges=edge_infos,
            joints=joints,
            warnings=warnings,
            join_style=join_style_value,
            miter_limit=miter_limit_value,
            outward_sign=outward_sign,
            notches=notches,
            qty=self.qty,
            quantity=self.quantity,
            on_fold=self.on_fold,
            material=self.material,
            note=self.note,
            grainline=self.grainline,
            holes=hole_results,
            fold_lines=fold_lines,
            internal_seams=internal_seams,
            miter_unequal_allowances=self.miter_unequal_allowances,
        )

    def mirror_join(self, axis: str = "x", at: float = 0.0) -> BuildResult:
        """Build the piece and complete it into a symmetric full piece (see BuildResult.mirror_join)."""
        return self.build().mirror_join(axis=axis, at=at)
