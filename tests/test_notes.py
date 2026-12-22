"""Tests for note / checklist blocks placed on Sheets."""

import numpy as np
import pytest

from myog_patterns import Piece, Sheet, using_units


def _rect(name: str = "panel") -> Piece:
    return (
        Piece(name, label="Panel")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .line_to((100, 50), allowance=0)
        .line_to((0, 50), allowance=0)
        .close(allowance=0)
    )


def test_bullet_and_checklist_notes_render_and_expand_auto_sheet() -> None:
    sheet = Sheet()
    sheet.add(_rect(), position=(0, 0))
    sheet.add_note(
        "Packing list",
        ["Tent", "Stakes", ("Stove", True)],
        position=(120, 10),
        checklist=True,
        font_size=4,
        width=50,
        line_height=1.3,
        color="#123456",
    )
    placed, sheet_w, _sheet_h, content_w, _content_h = sheet._layout()
    assert placed[0].low[0] + placed[0].shift[0] == pytest.approx(15.0)
    assert content_w >= 170.0
    assert sheet_w >= 200.0
    notes = sheet.placed_notes
    assert len(notes) == 1
    assert notes[0].spec.width == pytest.approx(50.0)
    assert notes[0].spec.title == "Packing list"
    svg = sheet.to_svg()
    for token in ("Packing list", "Tent", "Stakes", "Stove", 'class="note-checkbox"', 'class="note-check"', "#123456"):
        assert token in svg, token


def test_note_wraps_long_lines_and_uses_overrides() -> None:
    sheet = Sheet(width=140, height=120)
    sheet.add(_rect(), position=(0, 0))
    sheet.add_note(
        "Materials",
        ["A very long item that should wrap onto multiple lines in the note", ("Done item", True)],
        position=(80, 60),
        checklist=False,
        show_title=False,
        font_size=3,
        width=35,
        line_height=1.4,
        color="#aa0000",
    )
    sheet._layout()
    note = sheet.placed_notes[0]
    assert not note.spec.show_title
    assert len(note.spec.lines) >= 3
    assert all(line.kind in ("first", "continuation") for line in note.spec.lines)
    svg = sheet.to_svg()
    assert "Materials" not in svg
    assert 'class="note-bullet"' in svg
    assert "note-checkbox" not in svg
    assert 'width="140.00mm"' in svg
    assert 'clip-path="url(#sheet-clip)"' in svg


def test_notes_only_sheet_and_project_units() -> None:
    with using_units("cm"):
        sheet = Sheet(width=15, height=10)
        sheet.add_note("List", ["Milk", "Bread"], position=(1, 2), font_size=0.5, width=8)
        placed, sheet_w, sheet_h, _cw, _ch = sheet._layout()
    assert placed == []
    assert (sheet_w, sheet_h) == (pytest.approx(150.0), pytest.approx(100.0))
    note = sheet.placed_notes[0]
    assert note.spec.font_size == pytest.approx(5.0)
    assert note.spec.width == pytest.approx(80.0)
    assert np.allclose(note.anchor, [10.0, 20.0])


def test_tiled_pages_include_notes_with_clipping() -> None:
    sheet = Sheet(width=300, height=220)
    sheet.add(_rect(), position=(0, 0))
    sheet.add_note("Checklist", ["First item", ("Second item", True)], position=(210, 30), checklist=True, font_size=5, width=80)
    pages = sheet.render_tiled_pages(page="A4", orientation="portrait")
    assert len(pages) >= 2
    joined = "\n".join(page.svg or "" for page in pages)
    assert "Checklist" in joined and "First item" in joined and "Second item" in joined
    assert "note-checkbox" in joined and "note-check" in joined
    assert any("tile_notes_clip_" in (page.svg or "") for page in pages)


def test_note_validation_errors() -> None:
    sheet = Sheet()
    with pytest.raises(ValueError, match="font_size"):
        sheet.add_note("x", ["a"], font_size=0)
    with pytest.raises(ValueError, match="width"):
        sheet.add_note("x", ["a"], width=-1)
    with pytest.raises(ValueError, match="line_height"):
        sheet.add_note("x", ["a"], line_height=0)
    with pytest.raises(ValueError, match="color"):
        sheet.add_note("x", ["a"], color=" ")
    with pytest.raises(ValueError, match="rotation"):
        sheet.add_note("x", ["a"], rotation=float("inf"))
