"""Versioned serializable piece specifications and rebuild pipeline.

A piece spec is a plain JSON-compatible dictionary.  All lengths are stored in
canonical millimetres, independent of the process-wide project unit.  Raw
expressions, named point formulas and project instance data live in the editor;
the library spec contains evaluated coordinates and build operations.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping
from typing import Any

import numpy as np

from .piece import Annotation, BuildResult, Notch, Piece, edge_letter
from .units import using_units

PIECE_SPEC_FORMAT = "myog-piece"
PIECE_SPEC_VERSION = 1

_TOP_LEVEL_KEYS = {
    "format",
    "version",
    "units",
    "name",
    "label",
    "settings",
    "metadata",
    "points",
    "start",
    "connections",
    "internal_seams",
    "holes",
    "operations",
    "annotations",
}
_CONNECTION_TYPES = {
    "line",
    "parabola",
    "catenary",
    "tangent_arc",
    "biarc",
    "arc",
    "polyline",
    "spline",
    "arc3",
    "close",
}
_MULTI_POINT_TYPES = {"polyline", "spline", "arc3"}
_PARAMS_BY_TYPE = {
    "line": set(),
    "parabola": {"sag"},
    "catenary": {"sag"},
    "tangent_arc": set(),
    "biarc": {"split"},
    "arc": {"radius", "side", "large_arc"},
    "polyline": {"bend_radius"},
    "spline": {"tension"},
    "arc3": set(),
    "close": set(),
}
_OPERATION_TYPES = {"add_notch", "add_dart", "mirror_join", "mirror", "rotate", "translate", "rename"}
_INTERNAL_SEAM_TYPES = {"line", "polyline", "spline", "arc", "arc3", "parabola", "catenary"}
_INTERNAL_SEAM_PARAMS = {
    "line": set(),
    "polyline": {"bend_radius"},
    "spline": {"tension"},
    "arc": {"radius", "side", "large_arc"},
    "arc3": set(),
    "parabola": {"sag"},
    "catenary": {"sag"},
}


class PieceSpecError(ValueError):
    """Invalid piece specification; ``path`` points to the offending element."""

    def __init__(self, message: str, *, path: str | None = None):
        self.path = path or None
        text = f"{path}: {message}" if path else message
        super().__init__(text)


def _fail(message: str, path: str | None) -> None:
    raise PieceSpecError(message, path=path)


def _p(path: str, suffix: str) -> str:
    """Join a spec path without a leading separator at the root."""
    return f"{path}.{suffix}" if path else suffix


def _mapping(value: Any, path: str, *, what: str = "value") -> Mapping:
    if not isinstance(value, Mapping):
        _fail(f"{what} must be an object/mapping", path)
    return value


def _list(value: Any, path: str, *, what: str = "value") -> list:
    if not isinstance(value, (list, tuple)):
        _fail(f"{what} must be a list", path)
    return list(value)


def _check_keys(data: Mapping, allowed: set[str], path: str | None) -> None:
    for key in data:
        if not isinstance(key, str):
            _fail(f"keys must be strings, got {key!r}", path)
    extra = sorted(set(data) - allowed)
    if extra:
        _fail(f"unknown field(s): {', '.join(extra)}", path)


def _text(value: Any, path: str, *, name: str, nonempty: bool = False) -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a string", path)
    if nonempty and not value.strip():
        _fail(f"{name} must be a non-empty string", path)
    return value


def _optional_text(value: Any, path: str, *, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, path, name=name)


def _number(
    value: Any,
    path: str,
    *,
    name: str,
    positive: bool = False,
    nonnegative: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        _fail(f"{name} must be a finite number", path)
    number = float(value)
    if not math.isfinite(number):
        _fail(f"{name} must be finite", path)
    if positive and number <= 0.0:
        _fail(f"{name} must be a positive number", path)
    if nonnegative and number < 0.0:
        _fail(f"{name} must be non-negative", path)
    return number


def _optional_number(
    data: Mapping,
    key: str,
    path: str,
    *,
    positive: bool = False,
    nonnegative: bool = False,
) -> float | None:
    value = data.get(key)
    if value is None:
        return None
    return _number(value, f"{path}.{key}" if path else key, name=key, positive=positive, nonnegative=nonnegative)


def _integer(value: Any, path: str, *, name: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(f"{name} must be an integer", path)
    if value < minimum:
        _fail(f"{name} must be at least {minimum}", path)
    return value


def _bool(value: Any, path: str, *, name: str) -> bool:
    if not isinstance(value, bool):
        _fail(f"{name} must be true or false", path)
    return value


def _point(value: Any, path: str, *, name: str = "point") -> tuple[float, float]:
    try:
        values = list(value)
    except TypeError:
        _fail(f"{name} must be a pair [x, y]", path)
    if len(values) != 2:
        _fail(f"{name} must be a pair [x, y]", path)
    return (
        _number(values[0], path, name=f"{name}[0]"),
        _number(values[1], path, name=f"{name}[1]"),
    )


def _check_header(spec: Any, path: str | None) -> Mapping:
    data = _mapping(spec, path or "spec", what="piece spec")
    _check_keys(data, _TOP_LEVEL_KEYS, path)
    if data.get("format") != PIECE_SPEC_FORMAT:
        _fail(
            f"unsupported piece spec format {data.get('format')!r}; expected {PIECE_SPEC_FORMAT!r}",
            f"{path}.format" if path else "format",
        )
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        _fail("version must be an integer", f"{path}.version" if path else "version")
    if version != PIECE_SPEC_VERSION:
        _fail(
            f"unsupported piece spec version {version} (this library supports version {PIECE_SPEC_VERSION})",
            f"{path}.version" if path else "version",
        )
    units = data.get("units", "mm")
    if units != "mm":
        _fail("piece spec lengths are stored in canonical millimetres; units must be 'mm'", f"{path}.units" if path else "units")
    return data


def _read_spec(spec: Any, path: str | None) -> dict[str, Any]:
    data = _check_header(spec, path)
    base = path or ""
    name = data.get("name")
    _text(name, _p(base, "name"), name="name", nonempty=True)
    label = _optional_text(data.get("label"), _p(base, "label"), name="label")
    settings = _mapping(data.get("settings", {}), _p(base, "settings"), what="settings")
    metadata = _mapping(data.get("metadata", {}), _p(base, "metadata"), what="metadata")
    points = _mapping(data.get("points"), _p(base, "points"), what="points")
    start = _mapping(data.get("start"), _p(base, "start"), what="start")
    connections = _list(data.get("connections"), _p(base, "connections"), what="connections")
    internal_seams = _list(
        data.get("internal_seams", []), _p(base, "internal_seams"), what="internal seams"
    )
    holes = _list(data.get("holes", []), _p(base, "holes"), what="holes")
    operations = _list(data.get("operations", []), _p(base, "operations"), what="operations")
    annotations = _list(data.get("annotations", []), _p(base, "annotations"), what="annotations")
    return {
        "path": path or "",
        "name": name,
        "label": label,
        "settings": settings,
        "metadata": metadata,
        "points": points,
        "start": start,
        "connections": connections,
        "internal_seams": internal_seams,
        "holes": holes,
        "operations": operations,
        "annotations": annotations,
    }


def _parse_notches(value: Any, path: str) -> list[Notch]:
    if value is None:
        return []
    if isinstance(value, Mapping) or (isinstance(value, numbers.Real) and not isinstance(value, bool)):
        items = [value]
    else:
        items = _list(value, path, what="notches")
    result: list[Notch] = []
    for index, item in enumerate(items):
        item_path = f"{path}[{index}]"
        if isinstance(item, numbers.Real) and not isinstance(item, bool):
            try:
                result.append(Notch(at=float(item)))
            except ValueError as exc:
                _fail(str(exc), item_path)
            continue
        data = _mapping(item, item_path, what="notch")
        _check_keys(data, {"at", "distance", "label"}, item_path)
        at = data.get("at")
        distance = data.get("distance")
        if (at is None) == (distance is None):
            _fail("notch needs exactly one of 'at' (fraction) or 'distance' (mm)", item_path)
        label = _optional_text(data.get("label"), f"{item_path}.label", name="label")
        try:
            if at is not None:
                result.append(Notch(at=_number(at, f"{item_path}.at", name="at"), label=label))
            else:
                result.append(
                    Notch(
                        distance=_number(distance, f"{item_path}.distance", name="distance", nonnegative=True),
                        label=label,
                    )
                )
        except ValueError as exc:
            _fail(str(exc), item_path)
    return result


def _parse_settings(data: Mapping, path: str) -> dict[str, Any]:
    settings = _mapping(data, path, what="settings")
    _check_keys(
        settings,
        {"join_style", "miter_limit", "tolerance", "offset_side", "miter_unequal_allowances"},
        path,
    )
    join_style = settings.get("join_style", "miter")
    if join_style not in ("miter", "bevel", "round"):
        _fail("join_style must be 'miter', 'bevel' or 'round'", f"{path}.join_style")
    offset_side = settings.get("offset_side", "left")
    if offset_side not in ("left", "right"):
        _fail("offset_side must be 'left' or 'right'", f"{path}.offset_side")
    miter_unequal = settings.get("miter_unequal_allowances", False)
    _bool(miter_unequal, f"{path}.miter_unequal_allowances", name="miter_unequal_allowances")
    return {
        "join_style": join_style,
        "miter_limit": _optional_number(settings, "miter_limit", path, positive=True) or 4.0,
        "tolerance": _optional_number(settings, "tolerance", path, positive=True) or 0.02,
        "offset_side": offset_side,
        "miter_unequal_allowances": miter_unequal,
    }


def _parse_metadata(data: Mapping, path: str) -> dict[str, Any]:
    metadata = _mapping(data, path, what="metadata")
    _check_keys(metadata, {"qty", "quantity", "on_fold", "material", "note", "grainline"}, path)
    qty = metadata.get("qty")
    if qty is not None and (isinstance(qty, bool) or not isinstance(qty, (str, int))):
        _fail("qty must be a string, positive integer or null", f"{path}.qty")
    quantity = metadata.get("quantity")
    if quantity is not None:
        quantity = _integer(quantity, f"{path}.quantity", name="quantity", minimum=1)
    on_fold = metadata.get("on_fold", False)
    _bool(on_fold, f"{path}.on_fold", name="on_fold")
    material = _optional_text(metadata.get("material"), f"{path}.material", name="material")
    note = _optional_text(metadata.get("note"), f"{path}.note", name="note")
    grainline = _optional_text(metadata.get("grainline"), f"{path}.grainline", name="grainline")
    return {
        "qty": qty,
        "quantity": quantity,
        "on_fold": on_fold,
        "material": material,
        "note": note,
        "grainline": grainline,
    }


def _build_piece(data: dict[str, Any], path: str) -> Piece:
    base = path
    settings = _parse_settings(data["settings"], _p(base, "settings"))
    metadata = _parse_metadata(data["metadata"], _p(base, "metadata"))
    try:
        piece = Piece(
            data["name"],
            label=data["label"],
            join_style=settings["join_style"],
            miter_limit=settings["miter_limit"],
            tolerance=settings["tolerance"],
            offset_side=settings["offset_side"],
            miter_unequal_allowances=settings["miter_unequal_allowances"],
            qty=metadata["qty"],
            quantity=metadata["quantity"],
            on_fold=metadata["on_fold"],
            material=metadata["material"],
            note=metadata["note"],
            grainline=metadata["grainline"],
        )
    except ValueError as exc:
        _fail(str(exc), base)

    points: dict[str, tuple[float, float]] = {}
    points_raw = data["points"]
    points_path = _p(base, "points")
    if len(points_raw) == 0:
        _fail("points must define at least the start point", points_path)
    for name, coords in points_raw.items():
        if not isinstance(name, str) or not name:
            _fail("point names must be non-empty strings", points_path)
        points[name] = _point(coords, _p(points_path, name), name="point")

    start_path = _p(base, "start")
    start = _mapping(data["start"], start_path, what="start")
    _check_keys(start, {"point", "corner_radius", "corner_allowance"}, start_path)
    start_name = start.get("point")
    if not isinstance(start_name, str) or start_name not in points:
        _fail(f"start point {start_name!r} is not defined in points", _p(start_path, "point"))
    corner_radius = _optional_number(start, "corner_radius", start_path, positive=True)
    corner_allowance = _optional_number(start, "corner_allowance", start_path, nonnegative=True)
    if corner_allowance is not None and corner_radius is None:
        _fail("corner_allowance requires corner_radius", _p(start_path, "corner_allowance"))
    try:
        piece.start(points[start_name], corner_radius=corner_radius, corner_allowance=corner_allowance)
    except ValueError as exc:
        _fail(str(exc), start_path)

    for index, raw in enumerate(data["connections"]):
        cpath = _p(base, f"connections[{index}]")
        conn = _mapping(raw, cpath, what="connection")
        _check_keys(
            conn,
            {
                "type",
                "to",
                "params",
                "allowance",
                "corner_radius",
                "corner_allowance",
                "notches",
                "fold",
                "folds",
                "label",
            },
            cpath,
        )
        kind = conn.get("type")
        if kind not in _CONNECTION_TYPES:
            _fail(f"unknown connection type {kind!r}", cpath)
        allowance = (
            0.0
            if conn.get("allowance") is None
            else _number(conn["allowance"], f"{cpath}.allowance", name="allowance", nonnegative=True)
        )
        corner_radius = _optional_number(conn, "corner_radius", cpath, positive=True)
        corner_allowance = _optional_number(conn, "corner_allowance", cpath, nonnegative=True)
        fold = _bool(conn.get("fold", False), f"{cpath}.fold", name="fold")
        folds_raw = conn.get("folds")
        folds: list[float] = []
        if folds_raw is not None:
            for fold_index, item in enumerate(_list(folds_raw, f"{cpath}.folds", what="folds")):
                folds.append(
                    _number(
                        item,
                        f"{cpath}.folds[{fold_index}]",
                        name="fold width",
                        positive=True,
                    )
                )
        label = _optional_text(conn.get("label"), f"{cpath}.label", name="label")
        notches = _parse_notches(conn.get("notches"), f"{cpath}.notches")
        params_raw = conn.get("params", {})
        params = _mapping(params_raw, f"{cpath}.params", what="params")
        _check_keys(params, _PARAMS_BY_TYPE[kind], f"{cpath}.params")

        if kind == "close":
            to = conn.get("to")
            if to is not None and (not isinstance(to, str) or to != start_name):
                _fail("close connection must target the start point or omit 'to'", f"{cpath}.to")
            if corner_radius is not None or corner_allowance is not None:
                _fail(
                    "close cannot have corner_radius/corner_allowance; set the start corner on start",
                    cpath,
                )
            try:
                piece.close(allowance=allowance, notches=notches, fold=fold, folds=folds, label=label)
            except ValueError as exc:
                _fail(str(exc), cpath)
            continue

        if kind in _MULTI_POINT_TYPES:
            raw_targets = conn.get("to")
            if not isinstance(raw_targets, (list, tuple)) or not raw_targets:
                _fail(f"{kind} needs a list of target points in 'to'", f"{cpath}.to")
            target_names = list(raw_targets)
            if kind == "arc3" and len(target_names) != 2:
                _fail("arc3 needs exactly two target points", f"{cpath}.to")
            targets = []
            for target_index, name in enumerate(target_names):
                if not isinstance(name, str) or name not in points:
                    _fail(
                        f"target point {name!r} is not defined in points",
                        f"{cpath}.to[{target_index}]",
                    )
                targets.append(points[name])
            if corner_allowance is not None and corner_radius is None:
                _fail("corner_allowance requires corner_radius", f"{cpath}.corner_allowance")
            common = dict(
                allowance=allowance,
                corner_radius=corner_radius,
                corner_allowance=corner_allowance,
                notches=notches,
                fold=fold,
                folds=folds,
                label=label,
            )
            try:
                if kind == "polyline":
                    bend = params.get("bend_radius", 0.0)
                    bend_value = _number(
                        bend, f"{cpath}.params.bend_radius", name="bend_radius", nonnegative=True
                    )
                    piece.polyline_to(targets, bend_radius=bend_value, **common)
                elif kind == "spline":
                    tension = params.get("tension", 0.5)
                    tension_value = _number(tension, f"{cpath}.params.tension", name="tension")
                    if not 0.0 <= tension_value <= 1.0:
                        _fail("tension must be between 0 and 1", f"{cpath}.params.tension")
                    piece.spline_to(targets, tension=tension_value, **common)
                else:
                    piece.arc3_to(targets[0], targets[1], **common)
            except PieceSpecError:
                raise
            except ValueError as exc:
                _fail(str(exc), cpath)
            continue

        to = conn.get("to")
        if not isinstance(to, str) or to not in points:
            _fail(f"target point {to!r} is not defined in points", f"{cpath}.to")
        if corner_allowance is not None and corner_radius is None:
            _fail("corner_allowance requires corner_radius", f"{cpath}.corner_allowance")
        target = points[to]
        common = dict(
            allowance=allowance,
            corner_radius=corner_radius,
            corner_allowance=corner_allowance,
            notches=notches,
            fold=fold,
            folds=folds,
            label=label,
        )
        try:
            if kind == "line":
                piece.line_to(target, **common)
            elif kind in ("parabola", "catenary"):
                if "sag" not in params:
                    _fail("params.sag is required", f"{cpath}.params")
                sag = _number(params["sag"], f"{cpath}.params.sag", name="sag")
                if kind == "parabola":
                    piece.parabola_to(target, sag=sag, **common)
                else:
                    piece.catenary_to(target, sag=sag, **common)
            elif kind == "tangent_arc":
                piece.tangent_arc_to(target, **common)
            elif kind == "arc":
                raw_radius = params.get("radius")
                radius = (
                    None
                    if raw_radius is None
                    else _number(raw_radius, f"{cpath}.params.radius", name="radius", positive=True)
                )
                side = params.get("side", "left")
                if side not in ("left", "right"):
                    _fail("side must be 'left' or 'right'", f"{cpath}.params.side")
                large_arc = _bool(params.get("large_arc", False), f"{cpath}.params.large_arc", name="large_arc")
                piece.arc_to(target, radius=radius, side=side, large_arc=large_arc, **common)
            else:
                split = params.get("split", 0.5)
                split_value = _number(split, f"{cpath}.params.split", name="split")
                if not 0.0 < split_value < 1.0:
                    _fail("split must be strictly between 0 and 1", f"{cpath}.params.split")
                piece.biarc_to(target, split=split_value, **common)
        except PieceSpecError:
            raise
        except ValueError as exc:
            _fail(str(exc), cpath)

    for index, raw in enumerate(data.get("internal_seams", [])):
        spath = _p(base, f"internal_seams[{index}]")
        seam = _mapping(raw, spath, what="internal seam")
        _check_keys(seam, {"kind", "label", "nodes", "params", "notches"}, spath)
        kind = seam.get("kind")
        if kind not in _INTERNAL_SEAM_TYPES:
            _fail(f"unknown internal seam kind {kind!r}", f"{spath}.kind")
        seam_label = _optional_text(seam.get("label"), f"{spath}.label", name="label")
        raw_nodes = _list(seam.get("nodes"), f"{spath}.nodes", what="nodes")
        if len(raw_nodes) < 2:
            _fail("internal seam needs at least two nodes", f"{spath}.nodes")
        nodes = [
            _point(node, f"{spath}.nodes[{node_index}]", name="node")
            for node_index, node in enumerate(raw_nodes)
        ]
        params_raw = seam.get("params", {})
        params = _mapping(params_raw, f"{spath}.params", what="params")
        _check_keys(params, _INTERNAL_SEAM_PARAMS[kind], f"{spath}.params")
        notches = _parse_notches(seam.get("notches"), f"{spath}.notches")
        kwargs: dict[str, Any] = {"kind": kind, "label": seam_label, "notches": notches}
        if kind == "polyline":
            bend = params.get("bend_radius", 0.0)
            kwargs["bend_radius"] = _number(
                bend, f"{spath}.params.bend_radius", name="bend_radius", nonnegative=True
            )
        elif kind == "spline":
            tension = params.get("tension", 0.5)
            tension_value = _number(tension, f"{spath}.params.tension", name="tension")
            if not 0.0 <= tension_value <= 1.0:
                _fail("tension must be between 0 and 1", f"{spath}.params.tension")
            kwargs["tension"] = tension_value
        elif kind in ("parabola", "catenary"):
            if "sag" not in params:
                _fail("params.sag is required", f"{spath}.params")
            kwargs["sag"] = _number(params["sag"], f"{spath}.params.sag", name="sag")
        elif kind == "arc":
            raw_radius = params.get("radius")
            radius = (
                None
                if raw_radius is None
                else _number(raw_radius, f"{spath}.params.radius", name="radius", positive=True)
            )
            side = params.get("side", "left")
            if side not in ("left", "right"):
                _fail("side must be 'left' or 'right'", f"{spath}.params.side")
            large_arc = _bool(
                params.get("large_arc", False), f"{spath}.params.large_arc", name="large_arc"
            )
            kwargs.update({"radius": radius, "side": side, "large_arc": large_arc})
        try:
            piece.add_internal_seam(nodes, **kwargs)
        except ValueError as exc:
            _fail(str(exc), spath)

    holes_raw = data["holes"]
    for index, raw in enumerate(holes_raw):
        hpath = _p(base, f"holes[{index}]")
        hole = _mapping(raw, hpath, what="hole")
        _check_keys(hole, {"contour", "allowance", "label", "join_style", "miter_limit"}, hpath)
        allowance = _optional_number(hole, "allowance", hpath, nonnegative=True)
        hole_label = _optional_text(hole.get("label"), f"{hpath}.label", name="label")
        join_style = hole.get("join_style")
        if join_style is not None and join_style not in ("miter", "bevel", "round"):
            _fail("join_style must be 'miter', 'bevel' or 'round'", f"{hpath}.join_style")
        miter_limit = _optional_number(hole, "miter_limit", hpath, positive=True)
        contour = _mapping(hole.get("contour"), f"{hpath}.contour", what="contour")
        contour_kind = contour.get("kind")
        if contour_kind == "polygon":
            _check_keys(contour, {"kind", "points"}, f"{hpath}.contour")
            polygon_raw = _list(contour.get("points"), f"{hpath}.contour.points", what="polygon points")
            if len(polygon_raw) < 3:
                _fail("polygon hole needs at least three points", f"{hpath}.contour.points")
            polygon = [
                _point(point, f"{hpath}.contour.points[{point_index}]", name="point")
                for point_index, point in enumerate(polygon_raw)
            ]
            contour_value: Any = polygon
        elif contour_kind == "piece":
            _check_keys(contour, {"kind", "spec"}, f"{hpath}.contour")
            spec_path = f"{hpath}.contour.spec"
            nested_data = _read_spec(contour.get("spec"), spec_path)
            if nested_data["operations"]:
                _fail("hole contour spec cannot contain operations", f"{spec_path}.operations")
            if nested_data["annotations"]:
                _fail("hole contour spec cannot contain annotations", f"{spec_path}.annotations")
            contour_value = _build_piece(nested_data, spec_path)
        else:
            _fail("contour.kind must be 'polygon' or 'piece'", f"{hpath}.contour.kind")
        try:
            piece.add_hole(
                contour_value,
                allowance=allowance,
                label=hole_label,
                join_style=join_style,
                miter_limit=miter_limit,
            )
        except ValueError as exc:
            _fail(str(exc), hpath)
    return piece


def piece_from_spec(spec: dict[str, Any]) -> Piece:
    """Rebuild a Piece builder from a versioned spec in canonical millimetres.

    Post-build operations and annotations are rejected here because a Piece is
    only a builder; use :func:`build_from_spec` for full specs.
    """
    data = _read_spec(spec, None)
    if data["operations"]:
        _fail("post-build operations require build_from_spec()", "operations")
    if data["annotations"]:
        _fail("annotations require build_from_spec()", "annotations")
    with using_units("mm"):
        return _build_piece(data, "")


def _operations_from_spec(result: BuildResult, operations: list, base: str) -> BuildResult:
    for index, raw in enumerate(operations):
        opath = _p(base, f"operations[{index}]")
        op = _mapping(raw, opath, what="operation")
        kind = op.get("type")
        if kind not in _OPERATION_TYPES:
            _fail(f"unknown operation type {kind!r}", opath)
        try:
            if kind == "add_notch":
                _check_keys(op, {"type", "edge", "at", "distance", "label"}, opath)
                edge = _integer(op.get("edge"), f"{opath}.edge", name="edge")
                at = None if op.get("at") is None else _number(op["at"], f"{opath}.at", name="at")
                distance = (
                    None
                    if op.get("distance") is None
                    else _number(op["distance"], f"{opath}.distance", name="distance", nonnegative=True)
                )
                label = _optional_text(op.get("label"), f"{opath}.label", name="label")
                result.add_notch(edge, at=at, distance=distance, label=label)
            elif kind == "add_dart":
                _check_keys(op, {"type", "edge", "at", "distance", "width", "depth", "apex", "label"}, opath)
                edge = _integer(op.get("edge"), f"{opath}.edge", name="edge")
                at = None if op.get("at") is None else _number(op["at"], f"{opath}.at", name="at")
                distance = (
                    None
                    if op.get("distance") is None
                    else _number(op["distance"], f"{opath}.distance", name="distance", nonnegative=True)
                )
                if op.get("width") is None:
                    _fail("width is required", f"{opath}.width")
                width = _number(op["width"], f"{opath}.width", name="width", positive=True)
                depth = (
                    None
                    if op.get("depth") is None
                    else _number(op["depth"], f"{opath}.depth", name="depth", positive=True)
                )
                apex = None
                if op.get("apex") is not None:
                    apex = _point(op["apex"], f"{opath}.apex", name="apex")
                label = _optional_text(op.get("label"), f"{opath}.label", name="label")
                result.add_dart(
                    edge, at=at, distance=distance, width=width, depth=depth, apex=apex, label=label
                )
            elif kind == "mirror_join":
                _check_keys(op, {"type", "axis", "at"}, opath)
                axis = op.get("axis", "x")
                if axis not in ("x", "y"):
                    _fail("axis must be 'x' or 'y'", f"{opath}.axis")
                at = 0.0 if op.get("at") is None else _number(op["at"], f"{opath}.at", name="at")
                result = result.mirror_join(axis=axis, at=at)
            elif kind == "mirror":
                _check_keys(op, {"type", "axis", "at"}, opath)
                axis = op.get("axis", "x")
                if axis not in ("x", "y"):
                    _fail("axis must be 'x' or 'y'", f"{opath}.axis")
                at = 0.0 if op.get("at") is None else _number(op["at"], f"{opath}.at", name="at")
                result = result.mirrored(axis=axis, at=at)
            elif kind == "rotate":
                _check_keys(op, {"type", "angle", "origin"}, opath)
                if op.get("angle") is None:
                    _fail("angle is required", f"{opath}.angle")
                angle = _number(op["angle"], f"{opath}.angle", name="angle")
                origin = (
                    (0.0, 0.0)
                    if op.get("origin") is None
                    else _point(op["origin"], f"{opath}.origin", name="origin")
                )
                result = result.rotated(angle, origin=origin)
            elif kind == "translate":
                _check_keys(op, {"type", "dx", "dy"}, opath)
                if op.get("dx") is None or op.get("dy") is None:
                    _fail("dx and dy are required", opath)
                dx = _number(op["dx"], f"{opath}.dx", name="dx")
                dy = _number(op["dy"], f"{opath}.dy", name="dy")
                result = result.translated(dx, dy)
            else:
                _check_keys(op, {"type", "name", "label"}, opath)
                name = _text(op.get("name"), f"{opath}.name", name="name", nonempty=True)
                label = _optional_text(op.get("label"), f"{opath}.label", name="label")
                result = result.renamed(name, label)
        except PieceSpecError:
            raise
        except (ValueError, TypeError) as exc:
            _fail(str(exc), opath)
    return result


def _annotations_from_spec(result: BuildResult, annotations: list, base: str) -> BuildResult:
    for index, raw in enumerate(annotations):
        apath = _p(base, f"annotations[{index}]")
        ann = _mapping(raw, apath, what="annotation")
        _check_keys(ann, {"text", "point", "size", "rotation", "anchor", "color"}, apath)
        text = _text(ann.get("text"), f"{apath}.text", name="text", nonempty=True)
        point = _point(ann.get("point"), f"{apath}.point", name="point")
        if ann.get("size") is None:
            size = None
        else:
            size = _number(ann["size"], f"{apath}.size", name="size", positive=True)
        rotation = 0.0 if ann.get("rotation") is None else _number(ann["rotation"], f"{apath}.rotation", name="rotation")
        anchor = ann.get("anchor", "start")
        if anchor not in ("start", "middle", "end"):
            _fail("anchor must be 'start', 'middle' or 'end'", f"{apath}.anchor")
        color = ann.get("color", "#222222")
        if not isinstance(color, str) or not color.strip():
            _fail("color must be a non-empty string", f"{apath}.color")
        try:
            result.add_annotation(
                text,
                point,
                size=size,
                rotation=rotation,
                anchor=anchor,
                color=color,
            )
        except ValueError as exc:
            _fail(str(exc), apath)
    return result


def build_from_spec(spec: dict[str, Any]) -> BuildResult:
    """Build a full piece result from a versioned spec.

    Spec lengths are canonical millimetres.  The pipeline builds the base
    piece, applies post-build ``operations`` in order, then adds
    ``annotations`` in final piece coordinates.
    """
    data = _read_spec(spec, None)
    with using_units("mm"):
        piece = _build_piece(data, "")
        try:
            result = piece.build()
        except ValueError as exc:
            raise PieceSpecError(f"piece {piece.name!r}: {exc}", path="build") from None
        result = _operations_from_spec(result, data["operations"], "")
        result = _annotations_from_spec(result, data["annotations"], "")
    return result


def _point_name_for(index: int) -> str:
    # A, B, ..., Z, AA, AB, ... (edge_letter already uses this scheme).
    return edge_letter(index)


def piece_to_spec(piece: Piece) -> dict[str, Any]:
    """Serialize a Piece builder to a versioned spec with canonical mm values."""
    if piece._start is None:
        raise PieceSpecError(f"piece {piece.name!r} has no start point; call start() before to_spec()", path="start")
    points: dict[str, list[float]] = {}
    coordinates: list[tuple[str, np.ndarray]] = []

    def add_point(point: np.ndarray, preferred: str | None = None) -> str:
        for name, existing in coordinates:
            if float(np.linalg.norm(point - existing)) < 1e-7:
                return name
        name = preferred or _point_name_for(len(coordinates))
        while name in points:
            name = _point_name_for(len(coordinates) + 1)
        points[name] = [float(point[0]), float(point[1])]
        coordinates.append((name, np.asarray(point, dtype=float).copy()))
        return name

    start_name = add_point(piece._start, "A")
    start_corner = piece._start_corner
    start_spec = {
        "point": start_name,
        "corner_radius": None if start_corner is None else float(start_corner.radius),
        "corner_allowance": None if start_corner is None or start_corner.allowance is None else float(start_corner.allowance),
    }

    connections: list[dict[str, Any]] = []
    for index, step in enumerate(piece._steps):
        closing = (
            piece._closed
            and index == len(piece._steps) - 1
            and float(np.linalg.norm(step.target - piece._start)) < 1e-7
        )
        kind = "close" if closing and step.kind == "line" else step.kind
        if closing and kind == "close":
            to_name: Any = None
            corner_radius = None
            corner_allowance = None
        elif kind in _MULTI_POINT_TYPES:
            names = [add_point(point) for point in step.via]
            names.append(add_point(step.target, start_name if closing else None))
            to_name = names
            corner = step.corner
            corner_radius = None if corner is None else float(corner.radius)
            corner_allowance = None if corner is None or corner.allowance is None else float(corner.allowance)
        else:
            to_name = add_point(step.target, start_name if closing else None)
            corner = step.corner
            corner_radius = None if corner is None else float(corner.radius)
            corner_allowance = None if corner is None or corner.allowance is None else float(corner.allowance)
        params: dict[str, Any] = {}
        if "sag" in step.params:
            params["sag"] = float(step.params["sag"])
        if "split" in step.params:
            params["split"] = float(step.params["split"])
        if "bend_radius" in step.params:
            params["bend_radius"] = float(step.params["bend_radius"])
        if "tension" in step.params:
            params["tension"] = float(step.params["tension"])
        if step.kind == "arc":
            radius_value = step.params.get("radius")
            params["radius"] = None if radius_value is None else float(radius_value)
            params["side"] = str(step.params.get("side", "left"))
            params["large_arc"] = bool(step.params.get("large_arc", False))
        notches = []
        for notch in step.notches:
            if notch.at is not None:
                notches.append({"at": float(notch.at), "distance": None, "label": notch.label})
            else:
                notches.append({"at": None, "distance": float(notch.distance), "label": notch.label})
        connections.append(
            {
                "type": kind,
                "to": to_name,
                "params": params,
                "allowance": float(step.allowance),
                "corner_radius": corner_radius,
                "corner_allowance": corner_allowance,
                "notches": notches,
                "fold": bool(step.fold),
                "folds": [float(width) for width in step.folds],
                "label": step.label,
            }
        )

    internal_seams_out = []
    for seam in piece._internal_seams:
        kind = seam["kind"]
        params_out: dict[str, Any] = {}
        if kind == "polyline":
            params_out["bend_radius"] = float(seam["params"].get("bend_radius", 0.0))
        elif kind == "spline":
            params_out["tension"] = float(seam["params"].get("tension", 0.5))
        elif kind in ("parabola", "catenary"):
            params_out["sag"] = float(seam["params"]["sag"])
        elif kind == "arc":
            radius_value = seam["params"].get("radius")
            params_out["radius"] = None if radius_value is None else float(radius_value)
            params_out["side"] = str(seam["params"].get("side", "left"))
            params_out["large_arc"] = bool(seam["params"].get("large_arc", False))
        notches_out = []
        for notch in seam["notches"]:
            if notch.at is not None:
                notches_out.append({"at": float(notch.at), "distance": None, "label": notch.label})
            else:
                notches_out.append({"at": None, "distance": float(notch.distance), "label": notch.label})
        internal_seams_out.append(
            {
                "kind": kind,
                "label": seam["label"],
                "nodes": [[float(node[0]), float(node[1])] for node in seam["nodes"]],
                "params": params_out,
                "notches": notches_out,
            }
        )

    holes = []
    for hole in piece._holes:
        contour: Piece = hole["contour"]
        holes.append(
            {
                "contour": {"kind": "piece", "spec": piece_to_spec(contour)},
                "allowance": None if hole["allowance"] is None else float(hole["allowance"]),
                "label": hole["label"],
                "join_style": hole["join_style"],
                "miter_limit": None if hole["miter_limit"] is None else float(hole["miter_limit"]),
            }
        )

    return {
        "format": PIECE_SPEC_FORMAT,
        "version": PIECE_SPEC_VERSION,
        "units": "mm",
        "name": piece.name,
        "label": piece.label,
        "settings": {
            "join_style": piece.join_style,
            "miter_limit": float(piece.miter_limit),
            "tolerance": float(piece.tolerance),
            "offset_side": piece.offset_side,
            "miter_unequal_allowances": bool(piece.miter_unequal_allowances),
        },
        "metadata": {
            "qty": piece.qty,
            "quantity": int(piece.quantity),
            "on_fold": bool(piece.on_fold),
            "material": piece.material,
            "note": piece.note,
            "grainline": piece.grainline,
        },
        "points": points,
        "start": start_spec,
        "connections": connections,
        "internal_seams": internal_seams_out,
        "holes": holes,
        "operations": [],
        "annotations": [],
    }
