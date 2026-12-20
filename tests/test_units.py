"""Tests for project-wide units (mm, cm, inch)."""

import numpy as np
import pytest

from myog_patterns import (
    Notch,
    Piece,
    Sheet,
    format_area,
    format_length,
    from_mm,
    get_units,
    set_units,
    to_mm,
    unit_label,
    using_units,
)
from myog_patterns.units import format_length_signed, normalize_unit


def test_default_units_and_aliases():
    assert get_units() == "mm"
    assert unit_label() == "mm"
    assert to_mm(2.0) == pytest.approx(2.0)
    for alias, expected in (
        ("mm", "mm"),
        ("millimeter", "mm"),
        ("MM", "mm"),
        ("cm", "cm"),
        ("centimetre", "cm"),
        ("in", "in"),
        ("inch", "in"),
        ("Inches", "in"),
        ('"', "in"),
    ):
        assert normalize_unit(alias) == expected
    with pytest.raises(ValueError, match="Unsupported unit"):
        normalize_unit("furlong")
    with pytest.raises(ValueError, match="Unsupported unit"):
        normalize_unit(None)


def test_set_units_and_using_units_context():
    assert set_units("cm") == "cm"
    assert get_units() == "cm" and unit_label() == "cm"
    assert to_mm(2.5) == pytest.approx(25.0)
    assert from_mm(25.0) == pytest.approx(2.5)
    assert set_units("inch") == "in"
    assert to_mm(1.0) == pytest.approx(25.4)
    with using_units("cm"):
        assert get_units() == "cm"
        with pytest.raises(RuntimeError):
            with using_units("inch"):
                assert get_units() == "in"
                raise RuntimeError("boom")
        assert get_units() == "cm"
    assert get_units() == "in"
    set_units("mm")
    assert get_units() == "mm"


def test_formatting_helpers():
    assert format_length(150.0) == "150.00 mm"
    assert format_length(10.0, None) == "10 mm"
    assert format_length(150.0, 2, "cm") == "15.00 cm"
    assert format_length(25.4, 2, "in") == "1.00 in"
    assert format_length(25.4, None, "inch") == "1 in"
    assert format_length_signed(-4.0) == "-4.00 mm"
    assert format_length_signed(4.0, 2, "cm") == "+0.40 cm"
    assert format_area(100.0) == "100.00 mm^2"
    assert format_area(100.0, 2, "cm") == "1.00 cm^2"
    assert format_area(645.16, 2, "in") == "1.00 in^2"


def test_piece_inputs_are_interpreted_in_project_units():
    mm_piece = (
        Piece("panel", label="Panel")
        .start((30, 0))
        .line_to((180, 0), allowance=5, notches=[0.5, Notch(distance=25, label="s")])
        .line_to((180, 110), allowance=5, corner_radius=20, corner_allowance=10)
        .line_to((30, 110), allowance=5)
        .close(allowance=5)
    ).build()
    with using_units("cm"):
        cm_piece = (
            Piece("panel", label="Panel")
            .start((3, 0))
            .line_to((18, 0), allowance=0.5, notches=[0.5, Notch(distance=2.5, label="s")])
            .line_to((18, 11), allowance=0.5, corner_radius=2, corner_allowance=1)
            .line_to((3, 11), allowance=0.5)
            .close(allowance=0.5)
        ).build()
    with using_units("inch"):
        inch_piece = (
            Piece("panel", label="Panel")
            .start((30 / 25.4, 0))
            .line_to((180 / 25.4, 0), allowance=5 / 25.4, notches=[0.5, Notch(distance=25 / 25.4, label="s")])
            .line_to((180 / 25.4, 110 / 25.4), allowance=5 / 25.4, corner_radius=20 / 25.4, corner_allowance=10 / 25.4)
            .line_to((30 / 25.4, 110 / 25.4), allowance=5 / 25.4)
            .close(allowance=5 / 25.4)
        ).build()
    for other in (cm_piece, inch_piece):
        assert np.allclose(other.stitch, mm_piece.stitch, atol=1e-7)
        assert np.allclose(other.cut, mm_piece.cut, atol=1e-7)
        assert [e.allowance for e in other.edges] == pytest.approx([e.allowance for e in mm_piece.edges])
        assert other.notches[1].distance == pytest.approx(25)
        assert other.notches[0].label is None and other.notches[1].label == "s"


def test_curves_sag_and_holes_darts_follow_units():
    with using_units("cm"):
        piece = (
            Piece("tarp")
            .start((0, 0))
            .parabola_to((10, 0), sag=1, allowance=0.5)
            .catenary_to((10, 6), sag=0.8, allowance=0.5)
            .line_to((0, 6), allowance=0.5)
            .close(allowance=0.5)
        )
        panel = (
            Piece("panel")
            .start((0, 0))
            .line_to((20, 0), allowance=0.5)
            .line_to((20, 12), allowance=0.5)
            .line_to((0, 12), allowance=0.5)
            .close(allowance=0.5)
        )
        panel.add_hole([(4, 4), (8, 4), (8, 7), (4, 7)], allowance=0.4, label="h")
        panel_result = panel.build()
    tarp_result = piece.build()
    parabola = next(edge for edge in tarp_result.edges if edge.kind == "parabola")
    catenary = next(edge for edge in tarp_result.edges if edge.kind == "catenary")
    assert parabola.info["sag"] == pytest.approx(10.0)
    assert catenary.info["sag"] == pytest.approx(8.0)
    hole = panel_result.holes[0]
    assert hole.cut.min(axis=0) == pytest.approx((44, 44))  # 0.4 cm = 4 mm inward
    assert hole.cut.max(axis=0) == pytest.approx((76, 66))

    with using_units("cm"):
        tarp_result.add_dart(0, at=0.5, width=1, depth=2, label="d")
        tarp_result.add_notch(0, distance=3, label="n")
    dart = tarp_result.darts[0]
    assert dart.width == pytest.approx(10.0) and dart.depth == pytest.approx(20.0)
    assert tarp_result.notches[-1].distance == pytest.approx(30.0)
    edge_length = tarp_result.edges[0].length
    assert tarp_result.notches[-1].at == pytest.approx(30.0 / edge_length)


def test_transforms_and_seams_use_project_units():
    from myog_patterns import match_seams

    with using_units("cm"):
        result = (
            Piece("panel")
            .start((0, 0))
            .line_to((10, 0), allowance=0.5, notches=[0.5])
            .line_to((10, 6), allowance=0.5)
            .close(allowance=0.5)
        ).build()
        moved = result.translated(2, 3)
        rotated = result.rotated(90, origin=(1, 1))
        mirrored = result.mirrored("x", at=5)
        half = Piece("half").start((0, 0)).line_to((4, 0)).line_to((4, 5)).line_to((0, 5))
        full = half.mirror_join(axis="x", at=0)
        match = match_seams(result.seam_part(0), result.seam_part(0, 0.5, 1.0), tolerance=0.2, warn=False)
    assert moved.stitch[0] == pytest.approx((20, 30))
    # origin (1, 1) cm = (10, 10) mm; (0, 0) rotated 90 degrees around it -> (20, 0) mm
    assert rotated.stitch[0] == pytest.approx((20, 0))
    assert mirrored.stitch[1, 0] == pytest.approx(0)  # x = 100 - 100 mm
    assert full.bounds[0] == pytest.approx((-40, 0)) and full.bounds[1] == pytest.approx((40, 50))
    assert match.length_a == pytest.approx(100.0) and match.length_b == pytest.approx(50.0)
    assert not match.matched
    # the message was produced while cm was active
    assert "10.00 cm" in match.message and "5.00 cm" in match.message
    assert "0.2 cm" in match.message


def test_summary_and_svg_labels_show_project_units(tmp_path):
    with using_units("cm"):
        piece = (
            Piece("panel", label="Panel")
            .start((0, 0))
            .line_to((12, 0), allowance=1)
            .line_to((12, 8), allowance=1)
            .line_to((0, 8), allowance=1)
            .close(allowance=1)
        )
        result = piece.build()
        summary = result.summary()
        assert "length 12.00 cm, allowance 1 cm" in summary
        assert "size stitch+cut: 14.00 cm x 10.00 cm" in summary
        assert "cm^2" in summary
        sheet = Sheet(title="cm sheet", show_length_table=True)
        sheet.add(result)
        svg = sheet.save(tmp_path / "cm.svg").read_text(encoding="utf-8")
    for token in ("12.00 cm", "5 x 5 cm", "14.0 x 10.0 cm", "1 cm"):
        assert token in svg, token
    assert "50 x 50 mm" not in svg
    assert "12.00 mm" not in svg

    with using_units("inch"):
        piece = (
            Piece("inch_panel", label="Inch panel")
            .start((0, 0))
            .line_to((2, 0), allowance=0.5)
            .line_to((2, 1), allowance=0.5)
            .line_to((0, 1), allowance=0.5)
            .close(allowance=0.5)
        )
        result = piece.build()
        inch_summary = result.summary()
        sheet = Sheet(title="inch sheet", show_length_table=True)
        sheet.add(result)
        svg = sheet.save(tmp_path / "inch.svg").read_text(encoding="utf-8")
    assert "2 x 2 in" in svg
    assert "2.00 in" in svg
    assert "0.5 in" in svg
    assert "in^2" in inch_summary
    assert "2.00 in" in inch_summary
