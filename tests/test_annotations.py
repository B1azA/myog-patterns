import numpy as np
import pytest

from myog_patterns import Annotation, Piece, Sheet, using_units


def _panel() -> Piece:
    return (
        Piece("panel", label="Panel")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .line_to((100, 50), allowance=0)
        .line_to((0, 50), allowance=0)
        .close(allowance=0)
    )


def test_add_annotation_defaults_and_validation() -> None:
    result = _panel().build()
    annotation = result.add_annotation("Cut lining here", (20, 25))
    assert isinstance(annotation, Annotation)
    assert annotation in result.annotations
    assert annotation.text == "Cut lining here"
    assert np.allclose(annotation.point, [20, 25])
    assert annotation.size == pytest.approx(4.0)
    assert annotation.rotation == 0.0 and annotation.anchor == "start"
    assert annotation.color == "#222222"
    with using_units("cm"):
        custom = result.add_annotation("  Notes  ", (2, 3), size=0.5, rotation=30, anchor="middle", color="#ff0000")
    assert custom.text == "Notes" and np.allclose(custom.point, [20, 30])
    assert custom.size == pytest.approx(5.0)
    assert custom.rotation == 30.0 and custom.anchor == "middle" and custom.color == "#ff0000"

    for args, kwargs in [
        (("", (0, 0)), {}),
        (("   ", (0, 0)), {}),
        (("two\nlines", (0, 0)), {}),
        ((5, (0, 0)), {}),
        (("ok", (0, 0)), {"size": 0}),
        (("ok", (0, 0)), {"size": -2}),
        (("ok", (0, 0)), {"size": True}),
        (("ok", (0, 0)), {"size": float("nan")}),
        (("ok", (0, 0)), {"rotation": float("inf")}),
        (("ok", (0, 0)), {"rotation": True}),
        (("ok", (0, 0)), {"anchor": "baseline"}),
        (("ok", (0, 0)), {"color": ""}),
        (("ok", (1, 2, 3)), {}),
    ]:
        with pytest.raises(ValueError):
            result.add_annotation(*args, **kwargs)


def test_annotation_bounds_expand_piece_bounds() -> None:
    result = _panel().build()
    low0, high0 = result.bounds
    result.add_annotation("Long note", (95, 25), size=4)
    low, high = result.bounds
    assert np.allclose(low, low0)
    assert high[0] > high0[0] + 15
    # Rotation, middle/end anchors and negative coordinates stay inside bounds.
    result.add_annotation("Centered", (50, 25), size=6, anchor="middle", rotation=90)
    result.add_annotation("At end", (10, 10), anchor="end")
    low, high = result.bounds
    for annotation in result.annotations:
        assert low[0] <= annotation.point[0] <= high[0] + 1e-9
    bounding = np.vstack([result.stitch, result.cut])
    assert high[0] > float(bounding[:, 0].max())


def test_annotation_transforms_rotate_and_move_but_stay_readable_when_mirrored() -> None:
    base = _panel().build()
    base.add_annotation("Label", (10, 20), rotation=15)
    moved = base.translated(5, 7)
    assert np.allclose(moved.annotations[0].point, [15, 27])
    assert moved.annotations[0].rotation == 15.0
    rotated = base.rotated(90)
    assert np.allclose(rotated.annotations[0].point, [-20, 10])
    assert rotated.annotations[0].rotation == pytest.approx(105.0)
    mirrored = base.mirrored("x")
    assert np.allclose(mirrored.annotations[0].point, [-10, 20])
    assert mirrored.annotations[0].rotation == 15.0
    # Original annotation is not modified by transforms.
    assert np.allclose(base.annotations[0].point, [10, 20])
    assert base.annotations[0].rotation == 15.0
    # A transformed copy keeps annotations independent in list membership.
    copied = base.renamed("copy")
    copied.add_annotation("Second", (1, 1))
    assert len(base.annotations) == 1 and len(copied.annotations) == 2


def test_annotations_in_svg_tiled_and_dxf() -> None:
    sheet = Sheet(title="Annotations")
    panel = _panel()
    sheet.add(panel)
    result = sheet.results[0]
    result.add_annotation("Poznámka k dílu", (50, 25), size=4, rotation=30, anchor="middle", color="#006600")
    svg = sheet.to_svg()
    assert 'class="annotation"' in svg
    assert "Poznámka k dílu" in svg
    assert 'fill="#006600"' in svg
    assert 'text-anchor="middle"' in svg
    assert "rotate(30 " in svg
    assert 'font-size="4.0"' in svg or 'font-size="4"' in svg

    pages = sheet.render_tiled_pages(page="A6")
    assert any("Poznámka k dílu" in (page.svg or "") for page in pages)

    dxf = sheet.to_dxf()
    assert "Poznámka k dílu" in dxf and "50\n30.0000" in dxf
    assert "Poznámka k dílu" not in sheet.to_dxf(include_text=False)

    # Manual placement transforms annotations together with the piece.
    manual = Sheet()
    manual.add(result, position=(10, 10), rotation=90)
    manual_svg = manual.to_svg()
    assert "Poznámka k dílu" in manual_svg
    assert "rotate(120 " in manual_svg
