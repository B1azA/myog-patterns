"""Project-wide display/input units.

Geometry is always stored and computed in millimetres internally. The project
unit (mm, cm or inch) controls how user-facing coordinates, dimensions and
allowances are interpreted on input and how lengths, areas and sizes are
formatted in reports, SVG sheets, DXF files and exports.
"""

from __future__ import annotations

from contextlib import contextmanager

_FACTORS = {"mm": 1.0, "cm": 10.0, "in": 25.4}
_LABELS = {"mm": "mm", "cm": "cm", "in": "in"}
_ALIASES = {
    "mm": "mm",
    "millimeter": "mm",
    "millimeters": "mm",
    "millimetre": "mm",
    "millimetres": "mm",
    "cm": "cm",
    "centimeter": "cm",
    "centimeters": "cm",
    "centimetre": "cm",
    "centimetres": "cm",
    "in": "in",
    "inch": "in",
    "inches": "in",
    '"': "in",
}

_current_unit = "mm"


def normalize_unit(unit: str) -> str:
    if not isinstance(unit, str):
        raise ValueError(f"Unsupported unit {unit!r}; use 'mm', 'cm' or 'inch'")
    key = unit.strip().lower()
    if key not in _ALIASES:
        raise ValueError(f"Unsupported unit {unit!r}; use 'mm', 'cm' or 'inch'")
    return _ALIASES[key]


def set_units(unit: str) -> str:
    """Set the project-wide unit ('mm', 'cm' or 'inch') and return its short name."""
    global _current_unit
    _current_unit = normalize_unit(unit)
    return _current_unit


def get_units() -> str:
    """Return the current project unit: 'mm', 'cm' or 'in'."""
    return _current_unit


def unit_label(unit: str | None = None) -> str:
    return _LABELS[normalize_unit(unit) if unit is not None else _current_unit]


def unit_factor(unit: str | None = None) -> float:
    """Millimetres per one unit (mm=1, cm=10, in=25.4)."""
    return _FACTORS[normalize_unit(unit) if unit is not None else _current_unit]


def to_mm(value: float, unit: str | None = None) -> float:
    """Convert a value given in `unit` (default: project unit) to millimetres."""
    return float(value) * unit_factor(unit)


def from_mm(value_mm: float, unit: str | None = None) -> float:
    """Convert millimetres to `unit` (default: project unit)."""
    return float(value_mm) / unit_factor(unit)


def area_factor(unit: str | None = None) -> float:
    """Square millimetres per one square unit (mm^2=1, cm^2=100, in^2=645.16)."""
    factor = unit_factor(unit)
    return factor * factor


def from_mm2(area_mm2: float, unit: str | None = None) -> float:
    return float(area_mm2) / area_factor(unit)


@contextmanager
def using_units(unit: str):
    """Temporarily switch the project unit (context manager)."""
    previous = _current_unit
    set_units(unit)
    try:
        yield get_units()
    finally:
        set_units(previous)


def format_length(value_mm: float, decimals: int | None = 2, unit: str | None = None) -> str:
    """Format a length given in mm in the project unit.

    With `decimals=2` (default) the number always has two decimals; with
    `decimals=None` trailing zeros are stripped (compact form).
    """
    label = unit_label(unit)
    number = from_mm(value_mm, unit)
    if decimals is None:
        text = f"{number:.3f}".rstrip("0").rstrip(".")
        if text in ("-0", ""):
            text = "0"
    else:
        text = f"{number:.{decimals}f}"
    return f"{text} {label}"


def format_length_signed(value_mm: float, decimals: int | None = 2, unit: str | None = None) -> str:
    """Like format_length but always includes an explicit sign (+/-)."""
    label = unit_label(unit)
    number = from_mm(value_mm, unit)
    sign = "+" if number >= 0 else "-"
    number = abs(number)
    if decimals is None:
        text = f"{number:.3f}".rstrip("0").rstrip(".")
        if text == "":
            text = "0"
    else:
        text = f"{number:.{decimals}f}"
    return f"{sign}{text} {label}"


def format_area(area_mm2: float, decimals: int = 2, unit: str | None = None) -> str:
    """Format an area given in mm^2 in square project units."""
    label = unit_label(unit)
    return f"{from_mm2(area_mm2, unit):.{decimals}f} {label}^2"
