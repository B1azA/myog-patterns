"""Tests for the SVG Sheet: layout, notches, edge labels, length tables, metadata."""

import numpy as np
import pytest

from myog_patterns import Notch, Piece, Sheet


def bag_panel() -> Piece:
    return (
        Piece(
            "bag_panel",
            label="Bag panel",
            qty=2,
            on_fold=True,
            material="silnylon",
            note="Add strap loops",
            grainline="vertical",
        )
        .start((30, 0))
        .line_to((180, 0), allowance=0, notches=[0.5, Notch(distance=30, label="strap")])
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10, fold=True)
    )


def test_sheet_add_and_save(tmp_path):
    sheet = Sheet(columns=2, margin=15, gap=20, title="Test sheet", show_points=True)
    piece = bag_panel()
    result = sheet.add(piece)
    assert result.name == "bag_panel" and result.closed
    # a prebuilt BuildResult is added as-is (same object)
    second = Piece("square").start((0, 0)).line_to((50, 0), allowance=5).line_to((50, 50), allowance=5).close(allowance=5).build()
    assert sheet.add(second) is second

    target = sheet.save(tmp_path / "nested" / "sheet.svg")
    text = target.read_text(encoding="utf-8")
    assert target.exists() and target.stat().st_size > 1000
    for token in ('class="cut"', 'class="stitch"', "calibration", 'id="bag_panel"', 'id="square"', "Test sheet", "50 x 50 mm"):
        assert token in text


def test_sheet_errors(tmp_path):
    with pytest.raises(ValueError, match="no pieces"):
        Sheet().save(tmp_path / "empty.svg")
    with pytest.raises(TypeError, match="Piece or a BuildResult"):
        Sheet().add("not a piece")

    sheet = Sheet()
    piece = Piece("dup").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close()
    sheet.add(piece)
    with pytest.raises(ValueError, match="already contains"):
        sheet.add(piece)

    for kwargs in ({"margin": -1}, {"gap": -1}, {"columns": 0}, {"notch_overhang": -1}):
        with pytest.raises(ValueError):
            Sheet(**kwargs)


def test_notches_rendering_and_toggle(tmp_path):
    piece = Piece("notched").start((0, 0)).line_to((60, 0), allowance=5, notches=[0.5, Notch(distance=15, label="mark")]).line_to((60, 40), allowance=5).close(allowance=5)
    with_notches = Sheet(show_notches=True, notch_color="#ff00aa")
    with_notches.add(piece)
    text = with_notches.save(tmp_path / "notches.svg").read_text(encoding="utf-8")
    assert 'class="notch"' in text
    assert 'class="notch-label"' in text and "mark" in text
    assert "#ff00aa" in text

    without = Sheet(show_notches=False)
    without.add(piece)
    text = without.save(tmp_path / "no_notches.svg").read_text(encoding="utf-8")
    assert 'class="notch"' not in text and "mark" not in text


def test_notches_added_after_build_are_rendered(tmp_path):
    result = Piece("late").start((0, 0)).line_to((50, 0), allowance=5).line_to((50, 30), allowance=5).close(allowance=5).build()
    result.add_notch(0, at=0.5, label="late-mark")
    sheet = Sheet()
    sheet.add(result)
    text = sheet.save(tmp_path / "late.svg").read_text(encoding="utf-8")
    assert 'class="notch"' in text and "late-mark" in text


def test_edge_labels_and_length_table(tmp_path):
    sheet = Sheet(columns=1, show_edge_labels=True, show_length_table=True)
    result = sheet.add(bag_panel())
    text = sheet.save(tmp_path / "table.svg").read_text(encoding="utf-8")
    assert 'class="edge-label"' in text
    assert 'class="length-table"' in text
    for token in ("Length", "Seam", "Type", "150.00 mm", "fillet_arc", "parabola"):
        assert token in text
    for edge in result.edges:
        assert f">{edge.letter}<" in text

    plain = Sheet()
    plain.add(bag_panel())
    plain_text = plain.save(tmp_path / "plain.svg").read_text(encoding="utf-8")
    assert 'class="edge-label"' not in plain_text
    assert 'class="length-table"' not in plain_text


def test_metadata_fold_and_grainline_are_rendered(tmp_path):
    sheet = Sheet()
    sheet.add(bag_panel())
    text = sheet.save(tmp_path / "meta.svg").read_text(encoding="utf-8")
    for token in ("Bag panel", "Cut 2x", "Material: silnylon", "Note: Add strap loops", "Cut on fold", 'class="fold"', 'class="fold-label"', "cut on fold", 'class="grainline"', "grain", "strap"):
        assert token in text, token


def test_horizontal_grainline_and_metadata_without_fold_edge(tmp_path):
    piece = (
        Piece("flat", label="Flat piece", on_fold=True, grainline="horizontal")
        .start((0, 0))
        .line_to((80, 0), allowance=5)
        .line_to((80, 40), allowance=5)
        .close(allowance=5)
    )
    sheet = Sheet()
    sheet.add(piece)
    text = sheet.save(tmp_path / "flat.svg").read_text(encoding="utf-8")
    assert "Flat piece" in text and "Cut on fold" in text
    assert 'class="grainline"' in text
    assert 'class="fold-label"' not in text


def test_sheet_layout_reserves_room_for_length_table(tmp_path):
    with_table = Sheet(show_length_table=True)
    with_table.add(bag_panel())
    text_with = with_table.save(tmp_path / "with_table.svg").read_text(encoding="utf-8")
    without_table = Sheet(show_length_table=False)
    without_table.add(bag_panel())
    text_without = without_table.save(tmp_path / "without_table.svg").read_text(encoding="utf-8")
    assert 'class="length-table"' in text_with and 'class="length-table"' not in text_without
    # the sheet with the table is taller
    def sheet_height(svg_text: str) -> float:
        marker = 'viewBox="0 0 '
        start = svg_text.index(marker) + len(marker)
        return float(svg_text[start:].split()[1].rstrip('"'))

    assert sheet_height(text_with) > sheet_height(text_without)
