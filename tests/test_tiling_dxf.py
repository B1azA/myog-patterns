"""Tests for tiled printing (SVG pages + PDF) and DXF export."""

import re

import numpy as np
import pytest

from myog_patterns import PAPER_SIZES_MM, Piece, Sheet, export_dxf, using_units
from myog_patterns.tiling import resolve_paper


def make_sheet() -> Sheet:
    sheet = Sheet(columns=2, gap=20, title="Tiled test sheet")
    sheet.add(
        Piece("panel", label="Panel")
        .start((30, 0))
        .line_to((180, 0), allowance=0, notches=[0.5])
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10)
    )
    sheet.add(
        Piece("flap", label="Flap")
        .start((0, 60))
        .line_to((90, 60), allowance=10)
        .biarc_to((130, 30), allowance=10)
        .line_to((130, 0), allowance=10)
        .close(allowance=10)
    )
    return sheet


def test_paper_formats():
    for name in ("A4", "A3", "A0", "Letter", "Legal", "Tabloid"):
        assert name in PAPER_SIZES_MM
    assert resolve_paper("a4") == ("A4", 210.0, 297.0)
    assert resolve_paper("Letter")[0] == "Letter"
    assert resolve_paper("  a3 ")[1:] == (297.0, 420.0)
    with pytest.raises(ValueError, match="Unsupported paper format"):
        resolve_paper("A99")
    with pytest.raises(ValueError, match="Unsupported paper format"):
        resolve_paper(None)


def test_save_tiled_writes_svg_pages_and_pdf(tmp_path):
    sheet = make_sheet()
    output = sheet.save_tiled(tmp_path / "tiles", page="A4", orientation="portrait")
    assert output.page_name == "A4"
    assert (output.page_width, output.page_height) == pytest.approx((210.0, 297.0))
    assert output.columns >= 2 and output.rows >= 1
    assert output.page_count == output.columns * output.rows == len(output.pages)
    assert len(output.svg_paths) == output.page_count
    assert all(path.exists() and path.stat().st_size > 500 for path in output.svg_paths)
    assert output.pdf_path is not None and output.pdf_path.exists()
    pdf_bytes = output.pdf_path.read_bytes()
    assert pdf_bytes.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page[^s]", pdf_bytes)) == output.page_count
    summary = output.summary()
    assert "Tiled print: A4 210.00 x 297.00 mm" in summary and "pages" in summary

    first_svg = output.svg_paths[0].read_text(encoding="utf-8")
    assert 'viewBox="0 0 210.00 297.00"' in first_svg
    for token in (
        "Print at 100% (actual size)",
        "Tisknout 100 %",
        'class="reg-mark"',
        "50 mm check",
        "overlap 5.0 mm",
        "page 1/",
        "align registration marks",
    ):
        assert token in first_svg, token
    assert "clipPath" not in first_svg
    assert "page 2/" in output.svg_paths[-1].read_text(encoding="utf-8")
    # pieces are split across page boundaries; the grid produces multiple tiles
    assert output.pages[1].x0 > 0


def test_save_tiled_landscape_letter_and_options(tmp_path):
    sheet = make_sheet()
    landscape = sheet.save_tiled(
        tmp_path / "landscape",
        page="letter",
        orientation="landscape",
        overlap=0.0,
        printable_margin=12.0,
        pdf=False,
        svg=True,
        filename_prefix="tile",
    )
    assert landscape.page_width == pytest.approx(279.4)
    assert landscape.page_height == pytest.approx(215.9)
    assert landscape.overlap == pytest.approx(0.0)
    assert landscape.printable_margin == pytest.approx(12.0)
    assert landscape.pdf_path is None
    assert all(path.name.startswith("tile_") for path in landscape.svg_paths)
    svg = landscape.svg_paths[0].read_text(encoding="utf-8")
    assert "overlap 0.0 mm" in svg

    pdf_only = sheet.save_tiled(tmp_path / "pdfonly", page="A4", pdf=True, svg=False)
    assert pdf_only.svg_paths == [] and pdf_only.pdf_path is not None and pdf_only.pdf_path.exists()
    assert list((tmp_path / "pdfonly").glob("*.svg")) == []
    assert all(page.svg_path is None for page in pdf_only.pages)


def test_save_tiled_uses_project_units_for_explicit_options(tmp_path):
    with using_units("cm"):
        sheet = make_sheet_cm()
        output = sheet.save_tiled(tmp_path / "cm", page="A4", overlap=0.5, printable_margin=1.0, pdf=False)
    assert output.overlap == pytest.approx(5.0)
    assert output.printable_margin == pytest.approx(10.0)
    svg = output.svg_paths[0].read_text(encoding="utf-8")
    assert "overlap 0.5 cm" in svg


def make_sheet_cm() -> Sheet:
    sheet = Sheet(title="cm tiled")
    sheet.add(Piece("p", label="P").start((0, 0)).line_to((20, 0), allowance=1).line_to((20, 12), allowance=1).line_to((0, 12), allowance=1).close(allowance=1))
    return sheet


def test_save_tiled_validation_errors(tmp_path):
    sheet = make_sheet()
    with pytest.raises(ValueError, match="orientation"):
        sheet.save_tiled(tmp_path / "x", orientation="diagonal")
    with pytest.raises(ValueError, match="overlap"):
        sheet.save_tiled(tmp_path / "x", overlap=-1)
    with pytest.raises(ValueError, match="printable_margin"):
        sheet.save_tiled(tmp_path / "x", printable_margin=-1)
    with pytest.raises(ValueError, match="printable margin is too large"):
        sheet.save_tiled(tmp_path / "x", page="A6", printable_margin=60)
    with pytest.raises(ValueError, match="overlap must be smaller"):
        sheet.save_tiled(tmp_path / "x", page="A4", overlap=250)
    with pytest.raises(ValueError, match="Unsupported paper format"):
        sheet.save_tiled(tmp_path / "x", page="B7")


def test_save_full_pdf(tmp_path):
    sheet = make_sheet()
    pdf = sheet.save_pdf(tmp_path / "sheet.pdf")
    data = pdf.read_bytes()
    assert pdf.exists() and data.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page[^s]", data)) == 1


# ---------------------------------------------------------------------- DXF


def _dxf_vertices_after(text: str, entity: str, layer: str) -> list[tuple[float, float]]:
    """Collect VERTEX coordinates of the first POLYLINE entity on a layer."""
    lines = text.splitlines()
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    start = None
    for index, (code, value) in enumerate(pairs):
        if code == "0" and value == entity:
            # look ahead for layer
            layer_value = None
            for j in range(index, min(index + 8, len(pairs))):
                if pairs[j][0] == "8":
                    layer_value = pairs[j][1]
                    break
            if layer_value == layer:
                start = index
                break
    assert start is not None, f"no {entity} on layer {layer}"
    vertices = []
    current = None
    index = start + 1
    while index < len(pairs) and not (pairs[index][0] == "0" and pairs[index][1] in ("SEQEND", "ENDSEC", "POLYLINE", "LINE")):
        code, value = pairs[index]
        if code == "0" and value == "VERTEX":
            if current is not None:
                vertices.append((current.get("10"), current.get("20")))
            current = {}
        elif code in ("10", "20") and current is not None:
            current[code] = float(value)
        index += 1
    if current is not None:
        vertices.append((current.get("10"), current.get("20")))
    return vertices


def test_dxf_export_structure_layers_and_coordinates(tmp_path):
    sheet = Sheet(columns=1, margin=10, gap=10, title="DXF")
    piece = Piece("hp", label="With hole").start((0, 0)).line_to((100, 0), allowance=5).line_to((100, 60), allowance=5).line_to((0, 60), allowance=5).close(allowance=5)
    piece.add_hole([(20, 20), (80, 20), (80, 40), (20, 40)], allowance=3, label="hole")
    result = sheet.add(piece)
    result.add_notch(0, at=0.5, label="notch")
    result.add_dart(0, at=0.5, width=10, depth=20, label="dart")
    path = sheet.save_dxf(tmp_path / "out.dxf")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("0\nSECTION\n2\nHEADER\n")
    assert "\n$ACADVER\n1\nAC1009\n" in text
    assert "$INSUNITS\n70\n4\n" in text  # millimetres
    assert "\n0\nEOF\n" in text
    for layer in ("CUT", "STITCH", "NOTCH", "FOLD", "DART", "LABEL"):
        assert f"\n2\n{layer}\n" in text
    # first cut polyline of the outer piece: vertices are in CAD y-up coordinates
    placed, sheet_width, sheet_height, _, _ = sheet._layout()
    shift = placed[0].shift
    cut_pts = result.cut + shift
    expected_first = (cut_pts[0][0], sheet_height - cut_pts[0][1])
    vertices = _dxf_vertices_after(text, "POLYLINE", "CUT")
    # the first CUT polyline is the outer cut loop (closed) with exactly len(cut) vertices
    assert len(vertices) == len(result.cut)
    assert vertices[0] == pytest.approx(expected_first, abs=1e-3)
    # hole cut and stitch loops follow as closed polylines
    assert text.count("\n0\nPOLYLINE\n") >= 4  # outer cut, outer stitch, hole cut, hole stitch
    assert "\n70\n1\n" in text  # closed flag
    assert "\n0\nLINE\n" in text and "\n8\nNOTCH\n" in text and "\n8\nDART\n" in text
    assert "\n0\nTEXT\n" in text and "\n1\nWith hole\n" in text


def test_dxf_units_override_and_no_text(tmp_path):
    sheet = Sheet(margin=10, gap=10)
    sheet.add(Piece("rect").start((0, 0)).line_to((100, 0), allowance=0).line_to((100, 50), allowance=0).line_to((0, 50), allowance=0).close(allowance=0))
    placed, _, sheet_height, _, _ = sheet._layout()
    shift = placed[0].shift
    # export in centimetres
    path = sheet.save_dxf(tmp_path / "cm.dxf", include_text=False, units="cm")
    text = path.read_text(encoding="utf-8")
    assert "$INSUNITS\n70\n5\n" in text
    assert "\n0\nTEXT\n" not in text
    x_first = (0.0 + shift[0]) / 10.0
    x_second = (100.0 + shift[0]) / 10.0
    assert f"\n{x_first:.4f}\n" in text and f"\n{x_second:.4f}\n" in text
    assert "\n0\nTEXT\n" not in text
    # inches
    path_in = sheet.save_dxf(tmp_path / "in.dxf", units="inch")
    assert "$INSUNITS\n70\n1\n" in path_in.read_text(encoding="utf-8")
    assert "$MEASUREMENT\n70\n0\n" in path_in.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported unit"):
        sheet.save_dxf(tmp_path / "bad.dxf", units="yard")


def test_export_dxf_top_level_and_validation(tmp_path):
    piece = Piece("p", label="P").start((0, 0)).line_to((50, 0), allowance=0).line_to((50, 30), allowance=0).close(allowance=0)
    path = export_dxf(piece, tmp_path / "single.dxf")
    assert path.exists() and "\n0\nPOLYLINE\n" in path.read_text(encoding="utf-8")
    path2 = export_dxf([piece, Piece("q").start((0, 0)).line_to((20, 0)).line_to((20, 20)).close()], tmp_path / "two.dxf")
    text = path2.read_text(encoding="utf-8")
    assert "\n1\nP\n" in text
    with pytest.raises(TypeError, match="export_dxf"):
        export_dxf(["not a piece"], tmp_path / "bad.dxf")


def test_tiled_print_trim_guides_only_on_right_and_bottom_shared_edges() -> None:
    sheet = Sheet(width=420, height=400)
    sheet.add(
        Piece("p").start((0, 0)).line_to((20, 0), allowance=0).line_to((20, 10), allowance=0).close(allowance=0),
        position=(10, 10),
    )
    pages = sheet.render_tiled_pages(page="A4", orientation="portrait")
    plan_columns = max(page.column for page in pages) + 1
    plan_rows = max(page.row for page in pages) + 1
    assert plan_columns >= 2 and plan_rows >= 2

    def attr(line: str, name: str) -> float:
        match = re.search(rf'{name}="([^"]+)"', line)
        assert match is not None, line
        return float(match.group(1))

    for page in pages:
        svg = page.svg or ""
        expect_vertical = page.column < plan_columns - 1
        expect_horizontal = page.row < plan_rows - 1
        assert svg.count('class="trim-cut"') == int(expect_vertical) + int(expect_horizontal), (
            page.index,
            page.column,
            page.row,
        )
        assert svg.count('class="trim-scissors"') == int(expect_vertical) + int(expect_horizontal)
        cut_lines = re.findall(r'<line[^>]*class="trim-cut"[^>]*/>', svg)
        for line in cut_lines:
            x1, x2, y1, y2 = attr(line, "x1"), attr(line, "x2"), attr(line, "y1"), attr(line, "y2")
            vertical_right = x1 == x2 == pytest.approx(200.0) and (y1, y2) == (pytest.approx(10.0), pytest.approx(287.0))
            horizontal_bottom = y1 == y2 == pytest.approx(287.0) and (x1, x2) == (pytest.approx(10.0), pytest.approx(200.0))
            assert vertical_right or horizontal_bottom, line
    # A single-page sheet needs no trim guides at all.
    single_sheet = Sheet(width=180, height=240)
    single_sheet.add(
        Piece("p").start((0, 0)).line_to((20, 0), allowance=0).line_to((20, 10), allowance=0).close(allowance=0),
        position=(10, 10),
    )
    single = single_sheet.render_tiled_pages(page="A4", orientation="portrait")
    assert len(single) == 1
    assert 'class="trim-cut"' not in (single[0].svg or "")
    assert 'class="trim-scissors"' not in (single[0].svg or "")
