"""Tests for seam length matching and notch suggestions."""

import warnings

import pytest

from myog_patterns import Piece, SeamMismatchWarning, SeamPart, match_seams


def rect_piece(name: str, width: float, height: float = 60.0, allowance: float = 10.0):
    return (
        Piece(name)
        .start((0, 0))
        .line_to((width, 0), allowance=allowance)
        .line_to((width, height), allowance=allowance)
        .line_to((0, height), allowance=allowance)
        .close(allowance=allowance)
    ).build()


def test_seam_part_length_and_validation():
    result = rect_piece("panel", 100)
    whole = SeamPart(result, 0)
    part = SeamPart(result, 0, 0.25, 0.75, label="middle half")
    assert whole.length == pytest.approx(100)
    assert part.length == pytest.approx(50)
    assert whole.name == "panel:A"
    assert part.name == "middle half"
    assert result.edge_length(0) == pytest.approx(100)
    assert result.edge_length(0, 0.25, 0.75) == pytest.approx(50)
    assert result.seam_part(0, 0.0, 0.5).length == pytest.approx(50)

    with pytest.raises(ValueError, match="BuildResult"):
        SeamPart("not a result", 0)
    with pytest.raises(ValueError, match="out of range"):
        SeamPart(result, 9)
    with pytest.raises(ValueError, match="integer edge index"):
        SeamPart(result, True)
    with pytest.raises(ValueError, match="0 <= start < end <= 1"):
        SeamPart(result, 0, 0.5, 0.5)
    with pytest.raises(ValueError, match="0 <= start < end <= 1"):
        SeamPart(result, 0, -0.1, 0.5)
    with pytest.raises(ValueError, match="0 <= start < end <= 1"):
        SeamPart(result, 0, 0.2, 1.1)
    with pytest.raises(ValueError, match="label"):
        SeamPart(result, 0, label=123)


def test_match_seams_equal_within_tolerance_no_warning():
    panel = rect_piece("panel", 100)
    flap = rect_piece("flap", 99.6)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        match = match_seams(panel.seam_part(0), flap.seam_part(0), tolerance=0.5)
    assert caught == []
    assert match.matched and bool(match) is True
    assert match.length_a == pytest.approx(100) and match.length_b == pytest.approx(99.6)
    assert match.difference == pytest.approx(-0.4)
    assert "Seam match" in match.message and "within tolerance" in match.message


def test_match_seams_mismatch_warns_and_can_be_strict():
    panel = rect_piece("panel", 100)
    flap = rect_piece("flap", 95)

    with pytest.warns(SeamMismatchWarning, match="Seam mismatch") as record:
        match = match_seams(panel.seam_part(0, label="top"), flap.seam_part(0), tolerance=1.0)
    assert not match.matched and bool(match) is False
    assert match.difference == pytest.approx(-5.0)
    assert "top" in str(record[0].message) and "exceeds tolerance 1 mm" in match.message

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        silent = match_seams(panel.seam_part(0), flap.seam_part(0), tolerance=1.0, warn=False)
    assert caught == [] and not silent.matched

    with pytest.raises(ValueError, match="Seam mismatch"):
        match_seams(panel.seam_part(0), flap.seam_part(0), tolerance=1.0, warn=False, strict=True)

    # zero tolerance requires equal lengths
    assert not match_seams(panel.seam_part(0), rect_piece("x", 100.2).seam_part(0), warn=False).matched
    assert match_seams(panel.seam_part(0), rect_piece("x", 100.0).seam_part(0)).matched


def test_match_seams_uses_parts_of_edges():
    panel = rect_piece("panel", 100)
    flap = rect_piece("flap", 80)
    match = match_seams(
        panel.seam_part(0, 0.2, 0.7, label="panel part"),   # 50 mm
        flap.seam_part(0, 0.25, 0.875, label="flap part"),  # 50 mm
        tolerance=0.1,
    )
    assert match.matched
    assert match.length_a == pytest.approx(50) and match.length_b == pytest.approx(50)
    assert match.difference == pytest.approx(0)


def test_build_result_match_seam_convenience():
    panel = rect_piece("panel", 100)
    flap = rect_piece("flap", 98)
    match = panel.match_seam(0, flap, 0, tolerance=0.5, other_start=0.0, other_end=0.98, warn=False)
    # 100 mm vs 98 mm * 0.98 = 96.04 mm
    assert not match.matched
    assert match.length_b == pytest.approx(96.04)
    matching = panel.match_seam(0, flap, 0, tolerance=0.1, other_start=0.5, other_end=1.0, warn=False)
    assert matching.length_b == pytest.approx(49.0)


def test_match_seams_input_validation():
    result = rect_piece("panel", 100)
    part = result.seam_part(0)
    with pytest.raises(ValueError, match="tolerance"):
        match_seams(part, part, tolerance=-1)
    with pytest.raises(ValueError, match="tolerance"):
        match_seams(part, part, tolerance=float("nan"))
    with pytest.raises(TypeError, match="SeamPart"):
        match_seams(part, (result, 0))


def test_suggest_notches_whole_edges_and_parts():
    panel = rect_piece("panel", 100)
    flap = rect_piece("flap", 95)
    match = match_seams(panel.seam_part(0), flap.seam_part(0), tolerance=10.0)
    suggestion = match.suggest_notches(fractions=(0.25, 0.5, 0.75), labels=("q1", None, "q3"))
    assert [p.offset for p in suggestion.a] == pytest.approx([25, 50, 75])
    assert [p.offset for p in suggestion.b] == pytest.approx([23.75, 47.5, 71.25])
    assert [p.at for p in suggestion.a] == pytest.approx([0.25, 0.5, 0.75])
    assert [p.at for p in suggestion.b] == pytest.approx([0.25, 0.5, 0.75])
    assert [p.label for p in suggestion.a] == ["q1", None, "q3"]
    assert all(p.side == "a" for p in suggestion.a) and all(p.side == "b" for p in suggestion.b)
    assert all(p.result is panel and p.edge == 0 for p in suggestion.a)
    assert all(p.result is flap and p.edge == 0 for p in suggestion.b)
    text = suggestion.describe()
    assert "A: edge A of 'panel'" in text and "B: edge A of 'flap'" in text and "(q1)" in text

    # default fraction is the middle
    default = match.suggest_notches()
    assert len(default.a) == 1 and default.a[0].at == pytest.approx(0.5)

    # part of an edge maps fractions into the full edge
    part_match = match_seams(
        panel.seam_part(0, 0.2, 0.6),
        flap.seam_part(0, 0.4, 0.8),
        tolerance=10.0,
    )
    part_suggestion = part_match.suggest_notches(fractions=(0.5,))
    assert part_suggestion.a[0].at == pytest.approx(0.4)
    assert part_suggestion.b[0].at == pytest.approx(0.6)
    assert part_suggestion.a[0].offset == pytest.approx(20)
    assert part_suggestion.b[0].offset == pytest.approx(19)


def test_add_notches_adds_marks_to_both_results():
    panel = rect_piece("panel", 100)
    flap = rect_piece("flap", 95)
    match = match_seams(panel.seam_part(0), flap.seam_part(0), tolerance=1.0, warn=False)
    marks_a, marks_b = match.add_notches(fractions=(0.25, 0.5, 0.75), labels=("a", "mid", "c"))
    assert len(marks_a) == len(marks_b) == 3
    assert [n.point[0] for n in marks_a] == pytest.approx([25, 50, 75])
    assert [n.point[0] for n in marks_b] == pytest.approx([23.75, 47.5, 71.25])
    assert [n.label for n in marks_a] == ["a", "mid", "c"]
    assert [n.label for n in marks_b] == ["a", "mid", "c"]
    assert len(panel.notches) == len(flap.notches) == 3
    assert all(n.edge_letter == "A" for n in panel.notches + flap.notches)

    # adding on a later edge part uses the full edge fraction
    second_a, second_b = match_seams(
        panel.seam_part(0, 0.5, 1.0), flap.seam_part(0, 0.5, 1.0), tolerance=1.0, warn=False
    ).add_notches(fractions=0.5, labels="half")  # single fraction and single label are accepted
    assert second_a[0].at == pytest.approx(0.75) and second_b[0].at == pytest.approx(0.75)
    assert second_a[0].label == "half"
    assert len(panel.notches) == 4


def test_notch_fraction_and_label_validation():
    panel = rect_piece("panel", 100)
    match = match_seams(panel.seam_part(0), panel.seam_part(0), tolerance=0.0)
    for fractions in ((), (0.0,), (1.0,), (1.2,), (-0.2,), (float("nan"),)):
        with pytest.raises(ValueError, match="strictly between 0 and 1|At least one"):
            match.suggest_notches(fractions=fractions)
    with pytest.raises(ValueError, match="same length"):
        match.suggest_notches(fractions=(0.25, 0.5), labels=("one",))
    with pytest.raises(ValueError, match="strings or None"):
        match.suggest_notches(fractions=(0.5,), labels=(5,))
