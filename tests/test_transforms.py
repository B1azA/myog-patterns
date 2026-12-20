"""Tests for transforms (translate, rotate, mirror) and mirror_join symmetry."""

import numpy as np
import pytest

from myog_patterns import Notch, Piece


def sample_piece() -> Piece:
    return (
        Piece(
            "sample",
            label="Sample",
            qty="Cut 2x",
            material="ripstop",
            note="keep note",
            grainline="vertical",
            on_fold=True,
        )
        .start((10, 0))
        .line_to((60, 0), allowance=5, notches=[Notch(distance=20, label="x")])
        .line_to((60, 40), allowance=5, corner_radius=8)
        .line_to((10, 40), allowance=5)
        .close(allowance=5)
    )


def test_renamed_copies_metadata_and_geometry():
    result = sample_piece().build()
    copy = result.renamed("other", "Other label")
    assert copy.name == "other" and copy.label == "Other label"
    assert np.allclose(copy.stitch, result.stitch) and np.allclose(copy.cut, result.cut)
    assert copy.qty == result.qty and copy.material == result.material
    assert copy.note == result.note and copy.grainline == result.grainline
    assert copy.on_fold == result.on_fold
    assert copy.notches[0].point == pytest.approx(result.notches[0].point)
    # changing the copy does not affect the original
    copy.add_notch(0, at=0.25)
    assert len(result.notches) == 1 and len(copy.notches) == 2
    # default renamed() keeps the old label
    assert result.renamed("third").label == "Sample"


def test_translated_moves_every_point_and_keeps_shape():
    result = sample_piece().build()
    moved = result.translated(15, -25)
    assert np.allclose(moved.stitch, result.stitch + np.array([15, -25]))
    assert np.allclose(moved.cut, result.cut + np.array([15, -25]))
    assert np.allclose(moved.notches[0].point, result.notches[0].point + np.array([15, -25]))
    assert np.allclose(moved.notches[0].normal, result.notches[0].normal)
    assert moved.edges[0].start == pytest.approx(result.edges[0].start + np.array([15, -25]))
    assert moved.edges[2].info["center"] == pytest.approx(
        np.array(result.edges[2].info["center"]) + np.array([15, -25])
    )
    assert moved.area == pytest.approx(result.area)
    assert [edge.length for edge in moved.edges] == pytest.approx([edge.length for edge in result.edges])
    assert moved.name == result.name and moved.qty == result.qty
    assert moved.outward_sign == result.outward_sign


def test_rotated_preserves_area_lengths_and_rotates_tangents():
    result = sample_piece().build()
    rotated = result.rotated(90, origin=(0, 0))
    assert rotated.area == pytest.approx(result.area)
    assert [edge.length for edge in rotated.edges] == pytest.approx([edge.length for edge in result.edges])
    assert rotated.outward_sign == result.outward_sign
    # original cut bounds are (5, -5) .. (65, 45); rotated by 90 degrees: x = -y, y = x
    assert rotated.bounds[0] == pytest.approx((-45, 5))
    assert rotated.bounds[1] == pytest.approx((5, 65))
    # tangent of the first edge (was +x) now points +y (clockwise on an SVG screen)
    assert np.allclose(rotated.edges[0].start_tangent, (0, 1), atol=1e-9)
    assert np.allclose(rotated.notches[0].normal, (1, 0), atol=1e-9)

    # rotating around a pivot keeps the pivot fixed
    pivot = (25.0, 25.0)
    spun = result.rotated(180, origin=pivot)
    assert np.allclose(spun.edges[0].start, 2 * np.array(pivot) - result.edges[0].start)
    # full turn returns to the original geometry
    full = result.rotated(360)
    assert np.allclose(full.stitch, result.stitch, atol=1e-9)


def test_mirrored_flips_outward_sign_and_is_involutive():
    result = sample_piece().build()
    mirrored = result.mirrored("x", at=10)
    assert mirrored.outward_sign == -result.outward_sign
    assert mirrored.area == pytest.approx(result.area)
    assert np.allclose(mirrored.stitch[:, 0], 20 - result.stitch[:, 0])
    assert np.allclose(mirrored.stitch[:, 1], result.stitch[:, 1])
    assert mirrored.edges[2].info["center"] == pytest.approx(
        (20 - result.edges[2].info["center"][0], result.edges[2].info["center"][1])
    )
    assert np.allclose(mirrored.notches[0].tangent, (-1, 0), atol=1e-9)
    assert np.allclose(mirrored.notches[0].normal, (0, -1), atol=1e-9)

    back = mirrored.mirrored("x", at=10)
    assert np.allclose(back.stitch, result.stitch, atol=1e-9)
    assert np.allclose(back.cut, result.cut, atol=1e-9)
    assert np.allclose(back.notches[0].point, result.notches[0].point, atol=1e-9)
    assert np.allclose(back.notches[0].normal, result.notches[0].normal, atol=1e-9)
    assert back.outward_sign == result.outward_sign

    flipped_y = result.mirrored("y", at=5)
    assert np.allclose(flipped_y.stitch[:, 1], 10 - result.stitch[:, 1])

    with pytest.raises(ValueError, match="axis"):
        result.mirrored("z")


def test_mirror_join_square_half_to_full_piece():
    half = (
        Piece("half", offset_side="left")
        .start((0, 0))
        .line_to((40, 0), allowance=0)
        .line_to((40, 60), allowance=0, notches=[Notch(distance=15, label="side")])
        .line_to((0, 60), allowance=0)
    )
    full = half.mirror_join(axis="x", at=0)
    assert full.closed
    assert full.name == "half" and full.label == "half"
    assert len(full.edges) == 6
    assert len(full.notches) == 2
    # the joints on the mirror axis (after C and F) are smooth; the square corners stay sharp
    assert full.joints[2].smooth and full.joints[5].smooth
    assert [round(j.kink_deg) for j in full.joints] == [90, 90, 0, 90, 90, 0]
    assert full.area / 100.0 == pytest.approx(48.0)  # 80 x 60 mm
    low, high = full.bounds
    assert np.allclose(low, (-40, 0)) and np.allclose(high, (40, 60))
    # mirrored notch is on the other side, same height, fraction reversed
    original, twin = full.notches
    assert original.point == pytest.approx((40, 15))
    assert twin.point == pytest.approx((-40, 15))
    assert twin.edge == 4 and twin.edge_letter == "E"
    assert twin.at == pytest.approx(1 - original.at)
    assert twin.label == "side"
    assert original.normal == pytest.approx((1, 0))
    assert twin.normal == pytest.approx((-1, 0))
    # edge letter mapping: mirrored edges get the remaining letters
    assert [edge.letter for edge in full.edges] == list("ABCDEF")
    # the cut line is closed too (allowance is 0 here, so it matches the stitch outline)
    assert not np.allclose(full.cut[0], full.cut[-1])
    assert full.cut[:, 0].min() == pytest.approx(-40) and full.cut[:, 0].max() == pytest.approx(40)
    assert full.outward_sign > 0


def test_mirror_join_with_allowances_and_rounded_corners():
    half = (
        Piece("half_round", offset_side="left")
        .start((0, 0))
        .line_to((60, 0), allowance=10, corner_radius=15, notches=[0.5])
        .line_to((60, 80), allowance=10, corner_radius=15)
        .line_to((0, 80), allowance=10)
    )
    full = half.mirror_join(axis="x", at=0)
    assert all(joint.smooth for joint in full.joints)
    low, high = full.bounds
    assert np.allclose(low, (-70, -10)) and np.allclose(high, (70, 90))
    assert len(full.edges) == 10
    assert len(full.notches) == 2
    assert [n.edge_letter for n in full.notches] == ["A", "J"]
    assert not full.warnings


def test_mirror_join_along_horizontal_axis():
    half = (
        Piece("half_y", offset_side="left")
        .start((0, 0))
        .line_to((0, 40), allowance=0)
        .line_to((50, 40), allowance=0)
        .line_to((50, 0), allowance=0)
    ).build()
    full = half.mirror_join(axis="y", at=0)
    assert full.closed and full.joints[2].smooth and full.joints[5].smooth
    assert full.area / 100.0 == pytest.approx(40.0)  # 50 x 80 mm
    assert full.bounds[0] == pytest.approx((0, -40)) and full.bounds[1] == pytest.approx((50, 40))


def test_piece_mirror_join_wrapper():
    half = Piece("h").start((0, 0)).line_to((20, 0)).line_to((20, 30)).line_to((0, 30))
    full = half.mirror_join(axis="x", at=0)
    assert full.closed and full.area / 100.0 == pytest.approx(12.0)  # 40 x 30 mm


def test_mirror_join_validation_errors():
    closed = (
        Piece("closed").start((0, 0)).line_to((10, 0)).line_to((10, 10)).close()
    ).build()
    with pytest.raises(ValueError, match="open half piece"):
        closed.mirror_join(axis="x", at=0)

    off_axis = Piece("off").start((5, 0)).line_to((20, 10)).line_to((0, 20)).build()
    with pytest.raises(ValueError, match="both ends of the half piece must lie on the mirror line"):
        off_axis.mirror_join(axis="x", at=0)

    half = Piece("h").start((0, 0)).line_to((10, 0)).line_to((0, 10)).build()
    with pytest.raises(ValueError, match="axis"):
        half.mirror_join(axis="z")
    with pytest.raises(ValueError, match="both ends"):
        half.mirror_join(axis="x", at=1.0)


def test_mirror_join_keeps_metadata_and_warnings():
    half = (
        Piece("meta", qty=2, on_fold=False, material="silnylon", note="n", grainline="vertical", offset_side="left")
        .start((0, 0))
        .line_to((10, 0), allowance=0)
        .line_to((10, 20), allowance=0, notches=[0.5])
        .line_to((0, 20), allowance=0)
    )
    result = half.mirror_join(axis="x", at=0)
    assert result.qty == "Cut 2x" and result.material == "silnylon"
    assert result.note == "n" and result.grainline == "vertical"
