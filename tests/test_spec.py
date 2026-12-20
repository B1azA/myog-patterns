import copy
import json

import numpy as np
import pytest

from myog_patterns import (
    PIECE_SPEC_FORMAT,
    PIECE_SPEC_VERSION,
    Notch,
    Piece,
    PieceSpecError,
    build_from_spec,
    piece_from_spec,
    using_units,
)


def _assert_results_equal(a, b) -> None:
    assert a.name == b.name and a.label == b.label
    assert a.closed == b.closed and a.quantity == b.quantity and a.qty == b.qty
    assert a.material == b.material and a.note == b.note and a.grainline == b.grainline
    assert a.on_fold == b.on_fold
    assert np.allclose(a.stitch, b.stitch) and np.allclose(a.cut, b.cut)
    assert len(a.edges) == len(b.edges)
    for ea, eb in zip(a.edges, b.edges):
        assert ea.index == eb.index and ea.kind == eb.kind and ea.label == eb.label
        assert ea.fold == eb.fold
        assert ea.length == pytest.approx(eb.length) and ea.allowance == pytest.approx(eb.allowance)
        assert np.allclose(ea.points, eb.points)
    assert len(a.notches) == len(b.notches)
    for na, nb in zip(a.notches, b.notches):
        assert na.edge == nb.edge and na.at == pytest.approx(nb.at) and na.label == nb.label
        assert np.allclose(na.point, nb.point) and np.allclose(na.normal, nb.normal)
    assert len(a.darts) == len(b.darts)
    for da, db in zip(a.darts, b.darts):
        assert da.edge == db.edge and da.label == db.label
        assert da.width == pytest.approx(db.width) and da.depth == pytest.approx(db.depth)
        assert np.allclose(da.apex, db.apex)
    assert len(a.holes) == len(b.holes)
    for ha, hb in zip(a.holes, b.holes):
        assert ha.label == hb.label
        assert np.allclose(ha.stitch, hb.stitch) and np.allclose(ha.cut, hb.cut)
    assert len(a.annotations) == len(b.annotations)
    for aa, ab in zip(a.annotations, b.annotations):
        assert aa.text == ab.text and aa.anchor == ab.anchor and aa.color == ab.color
        assert aa.size == pytest.approx(ab.size) and aa.rotation == pytest.approx(ab.rotation)
        assert np.allclose(aa.point, ab.point)


def test_piece_spec_roundtrip_canonical_mm_across_units() -> None:
    with using_units("cm"):
        piece = (
            Piece(
                "panel",
                label="Bag panel",
                join_style="round",
                miter_limit=3.0,
                tolerance=0.05,
                offset_side="right",
                qty="Two panels",
                quantity=2,
                on_fold=False,
                material="silnylon",
                note="prototype",
                grainline="vertical",
            )
            .start((0, 0), corner_radius=1, corner_allowance=0.5)
            .line_to((10, 0), allowance=1, notches=[0.5, Notch(distance=2, label="strap")], fold=True, label="top")
            .parabola_to((10, 6), sag=-1, allowance=1, corner_radius=0.8)
            .catenary_to((0, 6), sag=2, allowance=1)
            .close(allowance=1, notches=[Notch(distance=3, label="bottom")])
        )
        piece.add_hole([(2, 2), (4, 2), (4, 3), (2, 3)], allowance=0.2, label="window")
        original = piece.build()
        spec = piece.to_spec()
    assert spec["format"] == PIECE_SPEC_FORMAT and spec["version"] == PIECE_SPEC_VERSION
    assert spec["units"] == "mm"
    assert spec["points"]["A"] == pytest.approx([0.0, 0.0])
    assert spec["points"]["B"] == pytest.approx([100.0, 0.0])
    assert spec["connections"][0]["allowance"] == pytest.approx(10.0)
    assert spec["connections"][0]["notches"][1]["distance"] == pytest.approx(20.0)
    assert spec["connections"][1]["params"]["sag"] == pytest.approx(-10.0)
    assert spec["connections"][1]["corner_radius"] == pytest.approx(8.0)
    assert spec["start"]["corner_radius"] == pytest.approx(10.0)
    assert spec["connections"][-1]["type"] == "close" and spec["connections"][-1]["to"] is None
    assert spec["connections"][-1]["notches"][0]["distance"] == pytest.approx(30.0)
    assert spec["settings"]["tolerance"] == pytest.approx(0.05)
    assert spec["metadata"]["quantity"] == 2 and spec["metadata"]["qty"] == "Two panels"
    assert spec["holes"][0]["contour"]["kind"] == "piece"
    assert spec["holes"][0]["allowance"] == pytest.approx(2.0)
    assert spec["operations"] == [] and spec["annotations"] == []

    encoded = json.dumps(spec)
    loaded = json.loads(encoded)
    with using_units("in"):
        rebuilt = Piece.from_spec(loaded)
        result = rebuilt.build()
        again = rebuilt.to_spec()
    _assert_results_equal(original, result)
    assert again == loaded
    # The spec values stay canonical mm regardless of the active unit.
    assert rebuilt._start[0] == pytest.approx(0.0)
    with pytest.raises(PieceSpecError):
        piece_from_spec({**spec, "units": "cm"})


def test_to_spec_supports_all_connection_types() -> None:
    piece = (
        Piece("arch")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .tangent_arc_to((130, 30), allowance=10)
        .line_to((130, 70), allowance=10)
        .close(allowance=10)
    )
    spec = piece.to_spec()
    assert [c["type"] for c in spec["connections"]] == ["line", "tangent_arc", "line", "close"]
    _assert_results_equal(piece.build(), build_from_spec(spec))

    flap = (
        Piece("flap")
        .start((0, 60))
        .line_to((90, 60), allowance=10)
        .biarc_to((130, 30), allowance=10, split=0.35)
        .line_to((130, 0), allowance=10)
        .close(allowance=10)
    )
    flap_spec = flap.to_spec()
    assert flap_spec["connections"][1]["type"] == "biarc"
    assert flap_spec["connections"][1]["params"]["split"] == pytest.approx(0.35)
    _assert_results_equal(flap.build(), build_from_spec(json.loads(json.dumps(flap_spec))))


def test_piece_to_spec_without_start_raises() -> None:
    with pytest.raises(PieceSpecError, match="has no start point") as info:
        Piece("empty").to_spec()
    assert info.value.path == "start"


def test_polygon_hole_and_nested_contour_from_spec() -> None:
    spec = {
        "format": PIECE_SPEC_FORMAT,
        "version": PIECE_SPEC_VERSION,
        "units": "mm",
        "name": "holed",
        "label": "Holed panel",
        "points": {"A": [0, 0], "B": [100, 0], "C": [100, 60], "D": [0, 60]},
        "start": {"point": "A"},
        "connections": [
            {"type": "line", "to": "B", "allowance": 10},
            {"type": "line", "to": "C", "allowance": 10},
            {"type": "line", "to": "D", "allowance": 10},
            {"type": "close", "allowance": 10},
        ],
        "holes": [
            {
                "contour": {"kind": "polygon", "points": [[20, 20], [40, 20], [40, 30], [20, 30]]},
                "allowance": 2,
                "label": "window",
            },
            {
                "contour": {
                    "kind": "piece",
                    "spec": {
                        "format": PIECE_SPEC_FORMAT,
                        "version": PIECE_SPEC_VERSION,
                        "name": "circ",
                        "points": {"A": [60, 20], "B": [80, 20], "C": [80, 40], "D": [60, 40]},
                        "start": {"point": "A"},
                        "connections": [
                            {"type": "line", "to": "B", "allowance": 0},
                            {"type": "line", "to": "C", "allowance": 0},
                            {"type": "line", "to": "D", "allowance": 0},
                            {"type": "close", "allowance": 0},
                        ],
                    },
                },
                "allowance": 1,
                "label": "pocket",
                "join_style": "round",
                "miter_limit": 3,
            },
        ],
    }
    result = build_from_spec(spec)
    assert [hole.label for hole in result.holes] == ["window", "pocket"]
    assert len(result.holes[0].cut) >= 4 and len(result.holes[1].cut) >= 4
    # Defaults: tolerance 0.02 mm, join_style miter, quantity 1.
    assert result.join_style == "miter" and result.quantity == 1
    piece = Piece.from_spec(spec)
    rebuilt = piece.build()
    _assert_results_equal(result, rebuilt)


def test_build_from_spec_operations_and_annotations() -> None:
    spec = {
        "format": PIECE_SPEC_FORMAT,
        "version": PIECE_SPEC_VERSION,
        "name": "square",
        "label": "Square",
        "points": {"A": [0, 0], "B": [100, 0], "C": [100, 50], "D": [0, 50]},
        "start": {"point": "A"},
        "connections": [
            {"type": "line", "to": "B", "allowance": 0},
            {"type": "line", "to": "C", "allowance": 0},
            {"type": "line", "to": "D", "allowance": 0},
            {"type": "close", "allowance": 0},
        ],
        "metadata": {"quantity": 2, "qty": "Two squares", "grainline": "vertical"},
        "operations": [
            {"type": "add_notch", "edge": 0, "at": 0.5, "label": "n"},
            {"type": "add_dart", "edge": 1, "distance": 25, "width": 10, "depth": 15, "label": "d"},
            {"type": "rotate", "angle": 90, "origin": [0, 0]},
            {"type": "translate", "dx": 10, "dy": 20},
            {"type": "rename", "name": "renamed", "label": "Renamed label"},
        ],
        "annotations": [
            {"text": "Final note", "point": [15, 25], "size": 4, "rotation": 30, "anchor": "middle", "color": "#123456"},
            {"text": "Defaults", "point": [0, 0]},
        ],
    }
    with using_units("cm"):
        result = build_from_spec(spec)
    assert result.name == "renamed" and result.label == "Renamed label"
    assert result.quantity == 2 and result.qty == "Two squares" and result.grainline == "vertical"
    assert np.allclose(result.stitch, [[10, 20], [10, 120], [-40, 120], [-40, 20]])
    assert len(result.notches) == 1
    assert result.notches[0].label == "n" and np.allclose(result.notches[0].point, [10, 70])
    assert len(result.darts) == 1 and result.darts[0].label == "d"
    assert np.allclose(result.darts[0].center, [-15, 120])
    assert result.darts[0].width == pytest.approx(10.0) and result.darts[0].depth == pytest.approx(15.0)
    first, second = result.annotations
    assert first.text == "Final note" and np.allclose(first.point, [15, 25])
    assert first.size == pytest.approx(4.0) and first.rotation == 30.0
    assert first.anchor == "middle" and first.color == "#123456"
    assert second.text == "Defaults" and second.size == pytest.approx(4.0)
    assert second.rotation == 0.0 and second.anchor == "start" and second.color == "#222222"


def test_build_from_spec_mirror_join_operation() -> None:
    spec = {
        "format": PIECE_SPEC_FORMAT,
        "version": PIECE_SPEC_VERSION,
        "name": "half",
        "points": {"A": [0, 0], "B": [50, 0], "C": [50, 100], "D": [0, 100]},
        "start": {"point": "A"},
        "connections": [
            {"type": "line", "to": "B", "allowance": 0},
            {"type": "line", "to": "C", "allowance": 0},
            {"type": "line", "to": "D", "allowance": 0},
        ],
        "operations": [{"type": "mirror_join", "axis": "x", "at": 0}],
    }
    result = build_from_spec(spec)
    assert result.closed is True
    assert len(result.edges) == 6
    assert np.allclose(result.stitch[:, 0].min(), -50.0) and np.allclose(result.stitch[:, 0].max(), 50.0)
    assert result.area == pytest.approx(100 * 100)


def _minimal_spec() -> dict:
    return {
        "format": PIECE_SPEC_FORMAT,
        "version": PIECE_SPEC_VERSION,
        "name": "p",
        "points": {"A": [0, 0], "B": [10, 0], "C": [10, 10]},
        "start": {"point": "A"},
        "connections": [
            {"type": "line", "to": "B", "allowance": 0},
            {"type": "line", "to": "C", "allowance": 0},
            {"type": "close", "allowance": 0},
        ],
    }


@pytest.mark.parametrize(
    ("mutate", "path_part", "message_part"),
    [
        (lambda s: s.update(format="other"), "format", "unsupported piece spec format"),
        (lambda s: s.update(version=99), "version", "unsupported piece spec version 99"),
        (lambda s: s.update(version=True), "version", "version must be an integer"),
        (lambda s: s.update(units="cm"), "units", "canonical millimetres"),
        (lambda s: s.update(extra=1), None, "unknown field"),
        (lambda s: s["points"].pop("B"), "connections[0].to", "target point 'B' is not defined"),
        (lambda s: s["start"].update(point="Z"), "start.point", "start point 'Z'"),
        (lambda s: s["connections"][0].update(type="spiral"), "connections[0]", "unknown connection type"),
        (lambda s: s["connections"][0].update(to="Z"), "connections[0].to", "not defined"),
        (lambda s: s["connections"][0].update(corner_allowance=1), "connections[0].corner_allowance", "requires corner_radius"),
        (lambda s: s["connections"][2].update(corner_radius=1), "connections[2]", "close cannot have corner_radius"),
        (lambda s: s["connections"][2].update(to="B"), "connections[2].to", "must target the start point"),
        (lambda s: s["connections"][2].update(unknown=1), "connections[2]", "unknown field"),
        (lambda s: s["connections"][0].setdefault("notches", []).append({"at": 0.5, "distance": 3}), "connections[0].notches[0]", "exactly one"),
        (lambda s: s.setdefault("holes", []).append({"contour": {"kind": "polygon", "points": [[0, 0], [1, 1]]}}), "holes[0].contour.points", "at least three"),
        (lambda s: s.setdefault("holes", []).append({"contour": {"kind": "nope"}}), "holes[0].contour.kind", "must be 'polygon' or 'piece'"),
        (lambda s: s.setdefault("operations", []).append({"type": "explode"}), "operations[0]", "unknown operation type"),
        (lambda s: s.setdefault("annotations", []).append({"text": "x", "point": [0, 0], "anchor": "top"}), "annotations[0].anchor", "anchor must be"),
    ],
)
def test_spec_validation_errors_have_context(mutate, path_part, message_part) -> None:
    spec = copy.deepcopy(_minimal_spec())
    mutate(spec)
    with pytest.raises(PieceSpecError, match=message_part) as info:
        build_from_spec(spec)
    if path_part is not None:
        assert info.value.path is not None and path_part in info.value.path
    assert message_part in str(info.value)


def test_connection_param_and_operation_errors() -> None:
    spec = _minimal_spec()
    spec["connections"][0] = {"type": "parabola", "to": "B", "allowance": 0}
    with pytest.raises(PieceSpecError, match=r"connections\[0\]\.params") as info:
        build_from_spec(spec)
    assert info.value.path == "connections[0].params"

    spec = _minimal_spec()
    spec["connections"][0]["params"] = {"sag": 5}
    with pytest.raises(PieceSpecError, match="unknown field") as info:
        build_from_spec(spec)
    assert info.value.path == "connections[0].params"

    spec = _minimal_spec()
    spec["connections"][0] = {"type": "biarc", "to": "B", "params": {"split": 1.5}}
    with pytest.raises(PieceSpecError, match=r"split must be strictly between 0 and 1"):
        build_from_spec(spec)

    spec = _minimal_spec()
    spec["operations"] = [{"type": "add_notch", "edge": 99, "at": 0.5}]
    with pytest.raises(PieceSpecError, match="Edge index 99 is out of range") as info:
        build_from_spec(spec)
    assert info.value.path == "operations[0]"

    spec = _minimal_spec()
    spec["operations"] = [{"type": "add_dart", "edge": 0, "at": 0.5, "width": 10, "depth": 5, "apex": [1, 1]}]
    with pytest.raises(PieceSpecError, match="exactly one") as info:
        build_from_spec(spec)
    assert info.value.path == "operations[0]"

    spec = _minimal_spec()
    spec["operations"] = [{"type": "rotate", "angle": "bad"}]
    with pytest.raises(PieceSpecError, match="angle must be a finite number") as info:
        build_from_spec(spec)
    assert info.value.path == "operations[0].angle"


def test_build_error_and_piece_from_spec_rejections() -> None:
    spec = _minimal_spec()
    spec["connections"] = [{"type": "close", "allowance": 0}]  # closing has no preceding steps
    with pytest.raises(PieceSpecError, match=r"connections\[0\]") as info:
        build_from_spec(spec)
    assert info.value.path == "connections[0]"

    spec = _minimal_spec()
    spec["operations"] = [{"type": "translate", "dx": 1, "dy": 2}]
    with pytest.raises(PieceSpecError, match="build_from_spec") as info:
        Piece.from_spec(spec)
    assert info.value.path == "operations"
    spec["operations"] = []
    spec["annotations"] = [{"text": "x", "point": [0, 0]}]
    with pytest.raises(PieceSpecError, match="build_from_spec") as info:
        Piece.from_spec(spec)
    assert info.value.path == "annotations"

    spec = _minimal_spec()
    spec["holes"] = [
        {
            "contour": {
                "kind": "piece",
                "spec": {**_minimal_spec(), "operations": [{"type": "translate", "dx": 1, "dy": 1}]},
            }
        }
    ]
    with pytest.raises(PieceSpecError, match="cannot contain operations") as info:
        build_from_spec(spec)
    assert info.value.path == "holes[0].contour.spec.operations"


def test_renamed_and_transformed_copies_are_deeply_independent() -> None:
    piece = (
        Piece("panel", qty="Cut 2x")
        .start((0, 0))
        .line_to((100, 0), allowance=5, notches=[0.5])
        .line_to((100, 50), allowance=5)
        .line_to((0, 50), allowance=5)
        .close(allowance=5)
    )
    piece.add_hole([(20, 20), (40, 20), (40, 30), (20, 30)], allowance=2, label="window")
    result = piece.build()
    result.add_dart(0, at=0.5, width=8, depth=10)
    result.add_notch(1, at=0.5, label="side")
    result.add_annotation("note", (10, 10))
    snapshot = {
        "stitch": result.stitch.copy(),
        "cut": result.cut.copy(),
        "edge_len": result.edges[0].length,
        "edge_label": result.edges[0].label,
        "edge_points": result.edges[0].points.copy(),
        "notch_point": result.notches[0].point.copy(),
        "hole_cut": result.holes[0].cut.copy(),
        "dart_apex": result.darts[0].apex.copy(),
        "annotation_point": result.annotations[0].point.copy(),
    }
    clone = result.renamed("copy", "Copy")
    clone.stitch[0, 0] = 999.0
    clone.cut[0, 1] = 888.0
    clone.edges[0].length = -1.0
    clone.edges[0].label = "changed"
    clone.edges[0].points[0, 0] = 777.0
    clone.notches[0].point[0] = 666.0
    clone.holes[0].cut[0, 0] = 555.0
    clone.darts[0].apex[0] = 444.0
    clone.annotations[0].point[0] = 333.0
    assert np.array_equal(result.stitch, snapshot["stitch"])
    assert np.array_equal(result.cut, snapshot["cut"])
    assert result.edges[0].length == snapshot["edge_len"]
    assert result.edges[0].label == snapshot["edge_label"]
    assert np.array_equal(result.edges[0].points, snapshot["edge_points"])
    assert np.array_equal(result.notches[0].point, snapshot["notch_point"])
    assert np.array_equal(result.holes[0].cut, snapshot["hole_cut"])
    assert np.array_equal(result.darts[0].apex, snapshot["dart_apex"])
    assert np.array_equal(result.annotations[0].point, snapshot["annotation_point"])
    assert "copy" == clone.name and clone.label == "Copy"
