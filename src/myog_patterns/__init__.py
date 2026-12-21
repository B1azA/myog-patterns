"""myog_patterns - pattern drafting helpers for MYOG projects (tents, bags, tarps...).

Public API::

    from myog_patterns import Notch, Piece, Sheet, set_units

    set_units("cm")                      # project-wide units: "mm", "cm" or "inch"

    panel = (
        Piece("bag_panel", label="Bag panel", qty="Cut 2x", material="silnylon")
        .start((3, 0))
        .line_to((18, 0), allowance=0, notches=[0.5])
        .parabola_to((18, 11), sag=1, allowance=1)
        .line_to((3, 11), allowance=0, corner_radius=3, corner_allowance=1)
        .close(allowance=1)
    )
    panel.build().summary()

    sheet = Sheet(columns=2, title="Demo", show_edge_labels=True, show_length_table=True)
    sheet.add(panel)
    sheet.save("demo.svg")
    sheet.save_tiled("print/", page="A4")        # tiled SVG pages + PDF
    sheet.save_dxf("demo.dxf")
    sheet.save_csv("overview.csv", fabric_width=150)
    sheet.save_json("overview.json", fabric_width=150)
"""

from .curves import Biarc, Catenary, CircularArc, Curve, Line, Parabola, SampledCurve, TangentArc
from .dxf import export_dxf
from .fabric import FabricLayout, FabricPlacement, layout_fabric, piece_material_area_mm2
from .geometry import as_point
from .overview import Overview, build_overview
from .parameters import ExpressionError, evaluate_expression, evaluate_variables
from .piece import Annotation, BuildResult, Dart, EdgeInfo, FoldLine, InternalSeam, InternalSeamNotch, JointInfo, Notch, NotchMark, Piece, edge_letter
from .spec import (
    PIECE_SPEC_FORMAT,
    PIECE_SPEC_VERSION,
    PieceSpecError,
    build_from_spec,
    piece_from_spec,
    piece_to_spec,
)
from .seams import (
    NotchPlacement,
    SeamMatch,
    SeamMismatchWarning,
    SeamNotchSuggestion,
    SeamPart,
    match_seams,
)
from .svg import Sheet
from .tiling import PAPER_SIZES_MM, TiledOutput, TiledPage, render_tiled_pages, save_full_pdf, save_tiled
from .units import (
    format_area,
    format_length,
    from_mm,
    from_mm2,
    get_units,
    set_units,
    to_mm,
    unit_label,
    using_units,
)

__all__ = [
    "Piece",
    "Sheet",
    "BuildResult",
    "EdgeInfo",
    "JointInfo",
    "Notch",
    "NotchMark",
    "Dart",
    "FoldLine",
    "InternalSeam",
    "InternalSeamNotch",
    "Annotation",
    "edge_letter",
    "PIECE_SPEC_FORMAT",
    "PIECE_SPEC_VERSION",
    "PieceSpecError",
    "build_from_spec",
    "piece_from_spec",
    "piece_to_spec",
    "SeamPart",
    "SeamMatch",
    "SeamNotchSuggestion",
    "NotchPlacement",
    "SeamMismatchWarning",
    "match_seams",
    "FabricLayout",
    "FabricPlacement",
    "layout_fabric",
    "piece_material_area_mm2",
    "Overview",
    "build_overview",
    "evaluate_expression",
    "evaluate_variables",
    "ExpressionError",
    "PAPER_SIZES_MM",
    "TiledOutput",
    "TiledPage",
    "render_tiled_pages",
    "save_tiled",
    "save_full_pdf",
    "export_dxf",
    "get_units",
    "set_units",
    "using_units",
    "to_mm",
    "from_mm",
    "from_mm2",
    "unit_label",
    "format_length",
    "format_area",
    "Curve",
    "Line",
    "Parabola",
    "Catenary",
    "SampledCurve",
    "CircularArc",
    "TangentArc",
    "Biarc",
    "as_point",
]
