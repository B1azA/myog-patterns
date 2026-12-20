"""Seam length matching and notch placement suggestions."""

from __future__ import annotations

import math
import warnings as _warnings
from dataclasses import dataclass, field

from .piece import BuildResult, NotchMark
from .units import format_length, format_length_signed, to_mm


class SeamMismatchWarning(UserWarning):
    """Issued when two matched seam parts differ by more than the tolerance."""


@dataclass(frozen=True)
class SeamPart:
    """A whole edge or a fraction range of an edge, used for seam matching.

    `start` and `end` are fractions of the edge's stitch length in 0..1.
    """

    result: BuildResult
    edge: int
    start: float = 0.0
    end: float = 1.0
    label: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.result, BuildResult):
            raise ValueError("SeamPart.result must be a BuildResult")
        if isinstance(self.edge, bool) or not isinstance(self.edge, int):
            raise ValueError("SeamPart.edge must be an integer edge index")
        if not 0 <= self.edge < len(self.result.edges):
            raise ValueError(
                f"Edge index {self.edge} is out of range (piece '{self.result.name}' has "
                f"{len(self.result.edges)} edges)"
            )
        start = float(self.start)
        end = float(self.end)
        if not math.isfinite(start) or not math.isfinite(end) or not 0.0 <= start < end <= 1.0:
            raise ValueError("SeamPart needs fractions with 0 <= start < end <= 1")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        if self.label is not None and not isinstance(self.label, str):
            raise ValueError("SeamPart.label must be a string or None")

    @property
    def edge_info(self):
        return self.result.edges[self.edge]

    @property
    def length(self) -> float:
        """Stitch length of the selected edge part in millimetres."""
        return (self.end - self.start) * self.edge_info.length

    @property
    def name(self) -> str:
        return self.label or f"{self.result.name}:{self.edge_info.letter}"


@dataclass
class NotchPlacement:
    """A suggested notch position on one side of a matched seam."""

    side: str
    result: BuildResult
    edge: int
    at: float
    offset: float
    label: str | None = None


@dataclass
class SeamNotchSuggestion:
    """Matching notch placements on both sides of a seam."""

    a: list[NotchPlacement] = field(default_factory=list)
    b: list[NotchPlacement] = field(default_factory=list)

    def describe(self) -> str:
        lines = []
        for placement in self.a:
            text = (
                f"A: edge {placement.result.edges[placement.edge].letter} of '{placement.result.name}' "
                f"at {format_length(placement.offset, 2)} from the part start"
            )
            if placement.label:
                text += f" ({placement.label})"
            lines.append(text)
        for placement in self.b:
            text = (
                f"B: edge {placement.result.edges[placement.edge].letter} of '{placement.result.name}' "
                f"at {format_length(placement.offset, 2)} from the part start"
            )
            if placement.label:
                text += f" ({placement.label})"
            lines.append(text)
        return "\n".join(lines)


def _normalize_fractions(fractions, labels) -> tuple[list[float], list[str | None]]:
    if isinstance(fractions, (int, float)) and not isinstance(fractions, bool):
        fractions = [fractions]
    values = [float(value) for value in fractions]
    if not values:
        raise ValueError("At least one notch fraction is required")
    for value in values:
        if not math.isfinite(value) or not 0.0 < value < 1.0:
            raise ValueError("Notch fractions must be strictly between 0 and 1")
    if labels is None:
        label_values: list[str | None] = [None] * len(values)
    elif isinstance(labels, str) and len(values) == 1:
        label_values = [labels]
    else:
        label_values = list(labels)
        if len(label_values) != len(values):
            raise ValueError("labels must have the same length as fractions")
        for label in label_values:
            if label is not None and not isinstance(label, str):
                raise ValueError("labels must be strings or None")
    return values, label_values


@dataclass
class SeamMatch:
    """Result of comparing two seam parts."""

    part_a: SeamPart
    part_b: SeamPart
    length_a: float
    length_b: float
    difference: float
    tolerance: float
    matched: bool
    message: str

    def __bool__(self) -> bool:
        return self.matched

    def suggest_notches(self, fractions=(0.5,), labels=None) -> SeamNotchSuggestion:
        """Suggest matching notch positions at the given fractions along both seam parts.

        A fraction f is measured along each matched seam part separately, so
        the notches line up when the two parts are sewn together. The
        placements carry `at` as a fraction of the whole edge (ready for
        `result.add_notch(edge, at=...)`) and `offset` in millimetres from the
        start of the matched part.
        """
        values, label_values = _normalize_fractions(fractions, labels)
        a_placements: list[NotchPlacement] = []
        b_placements: list[NotchPlacement] = []
        part_a, part_b = self.part_a, self.part_b
        for fraction, label in zip(values, label_values):
            a_at = part_a.start + fraction * (part_a.end - part_a.start)
            b_at = part_b.start + fraction * (part_b.end - part_b.start)
            a_placements.append(
                NotchPlacement("a", part_a.result, part_a.edge, a_at, fraction * part_a.length, label)
            )
            b_placements.append(
                NotchPlacement("b", part_b.result, part_b.edge, b_at, fraction * part_b.length, label)
            )
        return SeamNotchSuggestion(a=a_placements, b=b_placements)

    def add_notches(self, fractions=(0.5,), labels=None) -> tuple[list[NotchMark], list[NotchMark]]:
        """Add the suggested notches to both parts and return the created marks."""
        suggestion = self.suggest_notches(fractions, labels)
        marks_a = [
            placement.result.add_notch(
                placement.edge, at=min(max(placement.at, 0.0), 1.0), label=placement.label
            )
            for placement in suggestion.a
        ]
        marks_b = [
            placement.result.add_notch(
                placement.edge, at=min(max(placement.at, 0.0), 1.0), label=placement.label
            )
            for placement in suggestion.b
        ]
        return marks_a, marks_b


def match_seams(
    part_a: SeamPart,
    part_b: SeamPart,
    *,
    tolerance: float = 0.0,
    warn: bool = True,
    strict: bool = False,
) -> SeamMatch:
    """Compare two seam parts and report whether their stitch lengths match.

    - `tolerance` is the allowed absolute length difference in millimetres.
    - When the difference exceeds the tolerance the function emits a
      `SeamMismatchWarning` (unless `warn=False`) and raises `ValueError` when
      `strict=True`.
    - The returned `SeamMatch` contains lengths, difference, message, and
      `suggest_notches()` / `add_notches()` helpers.
    """
    tolerance_value = to_mm(float(tolerance))
    if not math.isfinite(tolerance_value) or tolerance_value < 0.0:
        raise ValueError("tolerance must be a non-negative length")
    if not isinstance(part_a, SeamPart) or not isinstance(part_b, SeamPart):
        raise TypeError("match_seams() expects two SeamPart objects")
    length_a = part_a.length
    length_b = part_b.length
    difference = length_b - length_a
    matched = abs(difference) <= tolerance_value + 1e-9
    if matched:
        message = (
            f"Seam match: '{part_a.name}' {format_length(length_a, 2)} vs "
            f"'{part_b.name}' {format_length(length_b, 2)} "
            f"(difference {format_length_signed(difference, 2)} within tolerance "
            f"{format_length(tolerance_value, None)})"
        )
    else:
        message = (
            f"Seam mismatch: '{part_a.name}' {format_length(length_a, 2)} vs "
            f"'{part_b.name}' {format_length(length_b, 2)} "
            f"(difference {format_length_signed(difference, 2)} exceeds tolerance "
            f"{format_length(tolerance_value, None)})"
        )
    match = SeamMatch(
        part_a=part_a,
        part_b=part_b,
        length_a=length_a,
        length_b=length_b,
        difference=difference,
        tolerance=tolerance_value,
        matched=matched,
        message=message,
    )
    if not matched:
        if strict:
            raise ValueError(message)
        if warn:
            _warnings.warn(message, SeamMismatchWarning, stacklevel=2)
    return match
