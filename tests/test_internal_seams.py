"""Tests for internal seam lines (sewing guides) and seam matching."""

import numpy as np
import pytest

from myog_patterns import Piece, Sheet, build_from_spec, match_seams, piece_to_spec, using_units


def rect_piece() -> Piece:
    return (
        Piece("panel", label="Panel")
        .start((0, 0))
        .line_to((100, 0), allowance=10)
        .line_to((100, 60), allowance=10)
        .line_to((0, 60), allowance=10)
        .close(allowance=10)
    )


def test_internal_seam_geometry_all_kinds() -> None:
    with using_units("cm"):
        piece = rect_piece()
        piece.add_internal_seam([(2, 2), (8, 2)], kind="line", label="strap line")
        piece.add_internal_seam([(2, 2), (4, 3), (6, 3), (8, 2)], kind="polyline", bend_radius=0.2)
        piece.add_internal_seam([(2, 4), (4, 5), (6, 5), (8, 4)], kind="spline", tension=0.5)
        piece.add_internal_seam([(2, 1), (8, 1)], kind="arc", radius=8, side="left")
        piece.add_internal_seam([(1, 1), (5, 2), (9, 1)], kind="arc3")
        piece.add_internal_seam([(1, 2), (9, 2)], kind="parabola", sag=1)
        piece.add_internal_seam([(1, 3), (9, 3)], kind="catenary", sag=-0.5)
        result = piece.build()
    assert len(result.internal_seams) == 7
    labels = [seam.label for seam in result.internal_seams]
    assert labels[0] == "strap line"
    assert result.internal_seams[0].length == pytest.approx(60.0)
    assert result.internal_seams[0].kind == "line"
    assert all(seam.length > 0 for seam in result.internal_seams)
    assert all(seam.index == i for i, seam in enumerate(result.internal_seams))


def test_internal_seam_validation() -> None:
    piece = rect_piece()
    with pytest.raises(ValueError, match="at least two"):
        piece.add_internal_seam([(0, 0)])
    with pytest.raises(ValueError, match="exactly 3"):
        piece.add_internal_seam([(0, 0), (10, 0)], kind="arc3")
    with pytest.raises(ValueError, match="requires sag"):
        piece.add_internal_seam([(0, 0), (10, 0)], kind="parabola")
    with pytest.raises(ValueError, match="not repeat consecutively"):
        piece.add_internal_seam([(0, 0), (0, 0), (10, 0)], kind="spline")
    with pytest.raises(ValueError, match="unknown|must be one of"):
        piece.add_internal_seam([(0, 0), (10, 0)], kind="bogus")
    with pytest.raises(ValueError, match="positive"):
        piece.add_internal_seam([(0, 0), (10, 0)], kind="arc", radius=0)


def test_internal_seam_notches_and_transforms() -> None:
    piece = rect_piece()
    piece.add_internal_seam([(10, 20), (90, 20)], label="horizontal", notches=[0.25, 0.75])
    result = piece.build()
    seam = result.internal_seams[0]
    assert [mark.at for mark in seam.notches] == [0.25, 0.75]
    assert seam.notches[0].label is None
    moved = result.translated(5, 10)
    assert np.allclose(moved.internal_seams[0].points, seam.points + [5, 10])
    assert np.allclose(moved.internal_seams[0].notches[0].point, seam.notches[0].point + [5, 10])

    rotated = result.rotated(90, origin=(0, 0))
    assert len(rotated.internal_seams[0].points) == len(seam.points)

    mirrored = result.mirrored("x", at=0)
    assert np.allclose(mirrored.internal_seams[0].points[:, 0], -seam.points[:, 0])
    assert np.allclose(mirrored.internal_seams[0].points[:, 1], seam.points[:, 1])

    mark = result.add_internal_seam_notch(0, at=0.5, label="mid")
    assert mark.distance == pytest.approx(seam.length * 0.5)
    assert result.internal_seams[0].notches[-1].label == "mid"


def test_internal_seam_spec_roundtrip() -> None:
    with using_units("cm"):
        piece = rect_piece()
        piece.add_internal_seam(
            [(2, 2), (5, 3), (8, 2)],
            kind="spline",
            label="curved strap",
            tension=0.7,
            notches=[0.5, {"at": None, "distance": None, "label": None}] if False else [0.5],
        )
        piece.add_internal_seam([(2, 4), (8, 4)], kind="arc", radius=5, side="right")
        piece.add_internal_seam([(1, 5), (9, 5)], kind="parabola", sag=-1)
        spec = piece.to_spec()
    assert spec["internal_seams"][0]["kind"] == "spline"
    assert spec["internal_seams"][0]["nodes"] == [[20.0, 20.0], [50.0, 30.0], [80.0, 20.0]]
    assert spec["internal_seams"][0]["params"]["tension"] == pytest.approx(0.7)
    assert spec["internal_seams"][1]["params"]["side"] == "right"
    rebuilt = build_from_spec(spec)
    original = piece.build()
    assert len(rebuilt.internal_seams) == len(original.internal_seams) == 3
    for a, b in zip(rebuilt.internal_seams, original.internal_seams):
        assert a.kind == b.kind and a.label == b.label
        assert a.length == pytest.approx(b.length)
        assert np.allclose(a.points, b.points)


def test_seam_matching_with_internal_seams_and_notches() -> None:
    panel = rect_piece()
    panel.add_internal_seam([(10, 0), (10, 30)], label="strap line")  # 30 mm line
    panel_result = panel.build()
    strap = (
        Piece("strap")
        .start((0, 0))
        .line_to((20, 0), allowance=0)
        .line_to((20, 30), allowance=0)
        .close(allowance=0)
    ).build()

    match = match_seams(
        panel_result.internal_seam_part(0), strap.seam_part(1), tolerance=0.1, warn=False
    )
    assert match.matched
    assert match.length_a == pytest.approx(30.0)
    assert match.length_b == pytest.approx(30.0)
    assert "panel:strap line" in match.message
    marks_a, marks_b = match.add_notches(0.5, labels="join")
    assert isinstance(marks_a[0], type(panel_result.internal_seams[0].notches[0]))
    assert marks_a[0].label == "join"
    assert marks_b[0].label == "join"
    assert panel_result.internal_seams[0].notches[-1].at == pytest.approx(0.5)
    assert strap.notches[-1].at == pytest.approx(0.5)

    second = rect_piece()
    second.add_internal_seam([(0, 10), (40, 10)], label="other")  # 40 mm
    second_result = second.build()
    internal_match = match_seams(
        panel_result.internal_seam_part(0),
        second_result.internal_seam_part(0),
        tolerance=0.1,
        warn=False,
    )
    assert not internal_match.matched
    assert internal_match.difference == pytest.approx(10.0)


def test_internal_seams_render_in_sheet_tiling_fabric_and_dxf(tmp_path) -> None:
    piece = rect_piece()
    piece.add_internal_seam(
        [(20, 20), (50, 30), (80, 20)],
        kind="spline",
        label="Strap line",
        notches=[0.5],
    )
    sheet = Sheet(show_notches=False, show_darts=False)
    sheet.add(piece)
    svg = sheet.to_svg()
    assert 'class="internal-seam"' in svg
    assert "Strap line" in svg
    assert 'class="internal-seam-notch"' in svg

    hidden = Sheet(show_internal_seams=False, show_notches=False, show_darts=False)
    hidden.add(piece)
    assert 'class="internal-seam"' not in hidden.to_svg()

    tiled = sheet.save_tiled(tmp_path / "tiles", page="A4", pdf=False)
    assert 'class="internal-seam"' in tiled.svg_paths[0].read_text(encoding="utf-8")

    fabric_svg = sheet.fabric_layout(100).to_svg_string(margin=0, show_info=False)
    assert 'class="internal-seam"' in fabric_svg

    dxf = sheet.to_dxf()
    assert "\n2\nSEAM\n" in dxf
    assert "\n8\nSEAM\n" in dxf
