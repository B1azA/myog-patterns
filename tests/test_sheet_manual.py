import numpy as np
import pytest

from myog_patterns import Piece, Sheet, using_units


def _rect(name: str = "panel", width: float = 100.0, height: float = 50.0) -> Piece:
    return (
        Piece(name, label="Panel")
        .start((0, 0))
        .line_to((width, 0), allowance=0)
        .line_to((width, height), allowance=0)
        .line_to((0, height), allowance=0)
        .close(allowance=0)
    )


def _triangle(name: str = "tri") -> Piece:
    return (
        Piece(name, label="Triangle")
        .start((0, 0))
        .line_to((100, 0), allowance=0)
        .line_to((0, 50), allowance=0)
        .close(allowance=0)
    )


def test_manual_placement_translation_and_rotation() -> None:
    sheet = Sheet()
    sheet.add(_rect(), position=(20, 30), rotation=90)
    assert sheet.manual_layout is True
    placed, sheet_width, sheet_height, content_w, content_h = sheet._layout()
    item = placed[0]
    assert np.allclose(item.high - item.low, [50.0, 100.0])
    assert np.allclose(item.low + item.shift, [35.0, 45.0])
    assert np.allclose(item.high + item.shift, [85.0, 145.0])
    assert content_w == pytest.approx(70.0)
    assert content_h == pytest.approx(130.0)
    assert sheet_width == pytest.approx(30.0 + 70.0)
    assert sheet_height == pytest.approx(15.0 + 130.0 + 20.0 + 50.0 + 15.0)


def test_mirror_flips_before_rotation_and_keeps_bounds() -> None:
    result = _triangle().build()
    oriented, low, high = Sheet._oriented_result(result, 0.0, True)
    assert np.allclose(low, result.bounds[0])
    assert np.allclose(high, result.bounds[1])
    original = result.cut
    mirrored = oriented.cut
    assert np.allclose(mirrored[:, 0], 100.0 - original[:, 0])
    assert np.allclose(mirrored[:, 1], original[:, 1])


def test_manual_positions_use_project_units_at_add_time() -> None:
    with using_units("cm"):
        sheet = Sheet()
        sheet.add(_rect(width=10.0, height=5.0), position=(2, 3), rotation=0)
        placed, *_ = sheet._layout()
    item = placed[0]
    assert np.allclose(item.low + item.shift, [35.0, 45.0])
    assert np.allclose(item.high - item.low, [100.0, 50.0])


def test_mixing_automatic_and_manual_placements_is_rejected() -> None:
    sheet = Sheet()
    sheet.add(_rect("auto"))
    with pytest.raises(ValueError, match="cannot mix automatic and explicit"):
        sheet.add(_rect("manual"), position=(0, 0))
    manual = Sheet()
    manual.add(_rect("manual"), position=(0, 0))
    with pytest.raises(ValueError, match="cannot mix automatic and explicit"):
        manual.add(_rect("auto"))


def test_manual_placement_validation() -> None:
    sheet = Sheet()
    with pytest.raises(ValueError, match="rotation and mirror require"):
        sheet.add(_rect("a"), rotation=90)
    with pytest.raises(ValueError, match="rotation and mirror require"):
        sheet.add(_rect("a"), mirror=True)
    for position, kwargs in [
        ((-1, 0), {}),
        ((0, 10), {"position": (0, float("nan"))}),
        ((1, 2, 3), {}),
        (("1", 2), {}),
        ((True, 2), {}),
    ]:
        with pytest.raises(ValueError):
            if "position" in kwargs:
                sheet.add(_rect("bad"), position=kwargs["position"])
            else:
                sheet.add(_rect("bad"), position=position)
    with pytest.raises(ValueError, match="rotation"):
        sheet.add(_rect("bad"), position=(0, 0), rotation=float("inf"))
    with pytest.raises(ValueError, match="mirror"):
        sheet.add(_rect("bad"), position=(0, 0), mirror="yes")  # type: ignore[arg-type]


def test_manual_sheet_exports_and_tiling(tmp_path) -> None:
    sheet = Sheet(title="Manual", show_edge_labels=True, show_length_table=True)
    sheet.add(_rect("panel"), position=(20, 30), rotation=15, mirror=True)
    text = sheet.to_svg()
    assert text.startswith("<svg")
    assert sheet.to_svg() == sheet.to_svg()
    dxf = sheet.to_dxf()
    assert "POLYLINE" in dxf and "Panel" in dxf
    pages = sheet.render_tiled_pages(page="A6")
    assert len(pages) >= 1 and all(page.svg for page in pages)
    output = sheet.save_tiled(tmp_path, page="A6", pdf=False)
    assert output.page_count == len(pages)
    names = {p.name for p in tmp_path.iterdir()}
    assert names == {p.svg_path.name for p in output.pages}


def test_manual_empty_sheet_error_and_single_unrotated_fast_path() -> None:
    with pytest.raises(ValueError, match="no pieces"):
        Sheet()._layout()
    sheet = Sheet()
    result = _rect().build()
    oriented, low, high = Sheet._oriented_result(result, 0.0, False)
    assert oriented is result
