"""
This script will write an Excel sheet with job listings from the DB

Run scripts/pull.py first if you want new jobs; this script never pulls anything.
"""

import sys
from contextlib import closing
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.styles.colors import Color
from openpyxl.utils import get_column_letter

from backend.core import db
from backend.core.dates import today

XLSX_FILE = Path.home() / "Desktop" / "jobs.xlsx"
COLUMNS = ["ats", "company_name", "title", "posted", "locations", "work_mode", "url"]
WIDTHS = [12, 25, 70, 14, 40, 12, 50]
FONT = "Arial"
GREY = "A6A6A6"
LINK_BLUE = "0563C1"
TODAY = Color(theme=1)  # Black, Text 1
YESTERDAY = Color(theme=1, tint=0.25)  # Black, Text 1, Lighter 25%


def age_color(posted: str) -> Color | str:
    """Today: black. Yesterday: black lightened 25%. Older: grey."""
    age = (today() - date.fromisoformat(posted)).days
    return TODAY if age <= 0 else YESTERDAY if age == 1 else GREY


def main() -> None:
    path = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else XLSX_FILE

    with closing(db.connect()) as con:
        kept = db.load_kept(con)  # same function the website uses
        total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    wb = Workbook()

    ws = wb.active
    if ws is None:
        raise RuntimeError("Workbook has no active worksheet")

    ws.title = "Jobs"
    for col, (name, width) in enumerate(zip(COLUMNS, WIDTHS, strict=True), start=1):
        head = ws.cell(row=1, column=col, value=name)
        head.font = Font(name=FONT, bold=True)
        head.fill = PatternFill("solid", start_color="DDE4EE")
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "D2"  # keep ats, company and title visible

    for job in kept:
        posted = job.posted or job.first_seen[:10]
        ws.append(
            [
                job.ats,
                job.company_name,
                job.title,
                posted,
                "; ".join(job.places),
                job.work_mode,
                job.url,
            ]
        )
        row = ws.max_row
        color = age_color(posted)
        for col in range(1, len(COLUMNS) + 1):
            cell = ws.cell(row=row, column=col)
            cell.font = Font(name=FONT, color=color)
            cell.alignment = Alignment(vertical="top")
            link = ws.cell(row=row, column=len(COLUMNS))
            if isinstance(link, Cell) and job.url and job.url.startswith("http"):
                link.hyperlink = job.url
                # today's links stay blue so they still look like links
                link.font = Font(
                    name=FONT,
                    color=LINK_BLUE if color is TODAY else color,
                    underline="single",
                )
        ws.auto_filter.ref = ws.dimensions

    if path.exists():
        path.unlink()  # start over rather than editing the old file
    wb.save(path)
    print(
        f"{len(kept)} jobs pass your filters, {total - len(kept)} are filtered out -> {path}"
    )


if __name__ == "__main__":
    main()
