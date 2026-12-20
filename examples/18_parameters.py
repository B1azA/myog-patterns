"""Parametric panel built from evaluated expressions.

Run: uv run python examples/18_parameters.py
"""

from pathlib import Path

from myog_patterns import Notch, Piece, Sheet, evaluate_expression, evaluate_variables

OUTPUT = Path(__file__).with_name("output") / "18_parameters.svg"

if __name__ == "__main__":
    globals_ = evaluate_variables({
        "W": 180,
        "H": "W * 0.65",
        "half": "W / 2",
        "seam": 10,
    })
    local = evaluate_variables(
        {
            "x0": "half - W / 2",
            "x1": "half + W / 2",
            "y0": 0,
            "y1": "H",
            "radius": "min(W, H) / 12",
            "sag": "H / 12",
            "notch_at": 0.5,
        },
        base=globals_,
    )
    notch_distance = evaluate_expression("notch_at * H / 2", local)

    A = (local["x0"], local["y0"])
    B = (local["x1"], local["y0"])
    C = (local["x1"], local["y1"])
    D = (local["x0"], local["y1"])

    panel = (
        Piece("parametric_panel", label="Parametric panel", qty=2, material="silnylon")
        .start(A, corner_radius=local["radius"], corner_allowance=local["seam"])
        .line_to(
            B,
            allowance=local["seam"],
            notches=[Notch(distance=notch_distance, label="strap")],
        )
        .parabola_to(C, sag=local["sag"], allowance=local["seam"])
        .line_to(
            D,
            allowance=local["seam"],
            corner_radius=local["radius"],
            corner_allowance=local["seam"],
        )
        .close(allowance=local["seam"])
    )

    print("Evaluated scope:", local)
    sheet = Sheet(title="Parametric expressions", show_edge_labels=True, show_length_table=True)
    result = sheet.add(panel)
    print(result.summary())
    print(f"\nSaved: {sheet.save(OUTPUT)}")
