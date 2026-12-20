"""Tiled printing: split the sheet into A4 pages with registration marks and a PDF.

Run: uv run python examples/14_print_tiled.py

Outputs into examples/output/14_print_a4/:
  - page_001.svg, page_002.svg, ...   one printable page per tile (print at 100 %)
  - page_tiled.pdf                    all pages in one multipage PDF
and examples/output/14_full_sheet.pdf for the whole sheet on a single page.
"""

from pathlib import Path

from myog_patterns import Piece, Sheet

OUTPUT_DIR = Path(__file__).with_name("output") / "14_print_a4"
FULL_PDF = Path(__file__).with_name("output") / "14_full_sheet.pdf"

if __name__ == "__main__":
    sheet = Sheet(columns=1, gap=20, title="Tiled print example")

    # A wide panel that does not fit on a single A4 page
    panel = (
        Piece("panel", label="Wide panel")
        .start((30, 0))
        .line_to((180, 0), allowance=0, notches=[0.5])
        .parabola_to((180, 110), sag=10, allowance=10)
        .line_to((30, 110), allowance=0, corner_radius=30, corner_allowance=10)
        .close(allowance=10)
    )
    pouch = (
        Piece("pouch", label="Pouch")
        .start((0, 0), corner_radius=20, corner_allowance=10)
        .line_to((120, 0), allowance=10, corner_radius=20)
        .line_to((120, 80), allowance=10, corner_radius=20)
        .line_to((0, 80), allowance=10, corner_radius=20)
        .close(allowance=10)
    )
    sheet.add(panel)
    sheet.add(pouch)

    # Defaults: overlap 5 mm, printable margin 10 mm (physical millimetres)
    tiled = sheet.save_tiled(OUTPUT_DIR, page="A4", orientation="portrait")
    print(tiled.summary())

    # Bonus: the whole untiled sheet as a single-page PDF
    sheet.save_pdf(FULL_PDF)
    print(f"Full-sheet PDF: {FULL_PDF}")
