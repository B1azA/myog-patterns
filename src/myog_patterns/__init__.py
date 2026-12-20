"""myog_patterns - pattern drafting helpers for MYOG projects (tents, bags, tarps...).

Public API::

    from myog_patterns import Notch, Piece, Sheet

    panel = (
        Piece("bag_panel", label="Bag panel", qty="Cut 2x", material="silnylon")
        .start((30, 0))
        .line_to((180, 0), allowance=0, notches=[0.5])
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10)
    )
    panel.build().summary()

    sheet = Sheet(columns=2, title="Demo", show_edge_labels=True, show_length_table=True)
    sheet.add(panel)
    sheet.save("demo.svg")
"""

from .curves import Biarc, Catenary, CircularArc, Curve, Line, Parabola, TangentArc
from .geometry import as_point
from .piece import BuildResult, EdgeInfo, JointInfo, Notch, NotchMark, Piece, edge_letter
from .svg import Sheet

__all__ = [
    "Piece",
    "Sheet",
    "BuildResult",
    "EdgeInfo",
    "JointInfo",
    "Notch",
    "NotchMark",
    "edge_letter",
    "Curve",
    "Line",
    "Parabola",
    "Catenary",
    "CircularArc",
    "TangentArc",
    "Biarc",
    "as_point",
]
