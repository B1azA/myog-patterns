from pathlib import Path

import pytest

from myog_patterns import (
    Piece,
    Sheet,
    export_dxf,
    layout_fabric,
    using_units,
)


def _rect(name: str = "panel", width: float = 120.0, height: float = 80.0) -> Piece:
    return (
        Piece(name, label="Panel", qty="Cut 2x", material="silnylon")
        .start((0, 0))
        .line_to((width, 0), allowance=10)
        .line_to((width, height), allowance=10)
        .line_to((0, height), allowance=10)
        .close(allowance=10)
    )


def _sheet() -> Sheet:
    sheet = Sheet(columns=2, title="In-memory test", show_edge_labels=True, show_length_table=True)
    sheet.add(_rect("panel_a"))
    sheet.add(_rect("panel_b", 90.0, 60.0))
    return sheet


def test_sheet_to_svg_matches_save(tmp_path: Path) -> None:
    sheet = _sheet()
    text = sheet.to_svg()
    assert isinstance(text, str)
    assert text.startswith("<svg")
    assert "cut" in text and "stitch" in text
    path = sheet.save(tmp_path / "sheet.svg")
    assert path.read_text(encoding="utf-8") == text


def test_render_tiled_pages_returns_svg_strings_without_files(tmp_path: Path) -> None:
    sheet = _sheet()
    pages = sheet.render_tiled_pages(page="A4")
    assert len(pages) >= 1
    for page in pages:
        assert page.svg is not None and page.svg.startswith("<svg")
        assert page.svg_path is None
        assert page.page_width == pytest.approx(210.0)
        assert page.page_height == pytest.approx(297.0)
    assert [page.index for page in pages] == list(range(1, len(pages) + 1))
    assert list(tmp_path.iterdir()) == []

    output = sheet.save_tiled(tmp_path, page="A4", pdf=False)
    assert output.page_count == len(pages)
    for page, rendered in zip(output.pages, pages):
        assert page.svg == rendered.svg
        assert page.svg_path is not None and page.svg_path.read_text(encoding="utf-8") == rendered.svg


def test_save_tiled_without_svg_or_pdf_writes_nothing(tmp_path: Path) -> None:
    sheet = _sheet()
    output = sheet.save_tiled(tmp_path / "out", page="A4", svg=False, pdf=False)
    assert output.page_count >= 1
    assert output.svg_paths == []
    assert output.pdf_path is None
    assert not (tmp_path / "out").exists()


def test_sheet_to_dxf_matches_file_and_respects_units(tmp_path: Path) -> None:
    sheet = _sheet()
    text = sheet.to_dxf()
    assert text.endswith("0\nEOF\n")
    assert "CUT" in text and "STITCH" in text and "LABEL" in text
    path = sheet.save_dxf(tmp_path / "sheet.dxf")
    assert path.read_text(encoding="utf-8") == text
    explicit = export_dxf(sheet, tmp_path / "cm.dxf", units="cm")
    assert explicit.read_text(encoding="utf-8") == sheet.to_dxf(units="cm")
    assert sheet.to_dxf(units="cm") != text
    assert "$INSUNITS\n70\n5" in sheet.to_dxf(units="cm")
    with using_units("cm"):
        assert sheet.to_dxf() == sheet.to_dxf(units="cm")


def test_overview_string_exports(tmp_path: Path) -> None:
    sheet = _sheet()
    overview = sheet.overview(fabric_width=150)
    json_text = overview.to_json_string()
    csv_text = overview.to_csv_string()
    assert json_text == overview.save_json(tmp_path / "overview.json").read_text(encoding="utf-8")
    assert csv_text == overview.save_csv(tmp_path / "overview.csv").read_bytes().decode("utf-8")
    assert json_text.lstrip().startswith("{") and '"units": "mm"' in json_text
    assert csv_text.startswith("name,label,qty,material")
    assert "TOTAL" in csv_text


def test_fabric_to_svg_string_matches_save(tmp_path: Path) -> None:
    layout = layout_fabric([_rect("a"), _rect("b", 60, 40)], 150.0)
    text = layout.to_svg_string(title="Fabric")
    assert text.startswith("<svg")
    path = layout.save_svg(tmp_path / "fabric.svg", title="Fabric")
    assert path.read_text(encoding="utf-8") == text
    assert "Fabric" in text
    bare = layout.to_svg_string(margin=0, show_info=False)
    assert 'width="150mm"' in bare or 'width="150.00mm"' in bare
    assert "Fabric:" not in bare
    assert bare == layout.save_svg(tmp_path / "bare.svg", margin=0, show_info=False).read_text(encoding="utf-8")
