"""UTF-8 CSV and Excel export with Persian-friendly BOM and column widths."""
from __future__ import annotations

import csv
import io

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from app.utils.persian import fa_num


def _rows_to_strings(rows: list[dict]) -> tuple[list[str], list[list[str]]]:
    if not rows:
        return [], []
    headers = list(rows[0].keys())
    data = [[fa_num(row.get(h, "")) if isinstance(row.get(h), (int, float)) else str(row.get(h) or "")
             for h in headers] for row in rows]
    return headers, data


def to_csv(rows: list[dict], title: str = "report") -> tuple[bytes, str]:
    headers, data = _rows_to_strings(rows)
    buf = io.StringIO()
    writer = csv.writer(buf)
    if headers:
        writer.writerow(headers)
        writer.writerows(data)
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), f"{title}.csv"


def to_excel(rows: list[dict], title: str = "report") -> tuple[bytes, str]:
    headers, data = _rows_to_strings(rows)
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31] or "Report"
    if headers:
        ws.append(headers)
        for row in data:
            ws.append(row)
        for idx, header in enumerate(headers, start=1):
            width = max(len(str(header)), *(len(str(r[idx - 1])) for r in data)) + 4
            ws.column_dimensions[get_column_letter(idx)].width = min(max(width, 12), 60)
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"{title}.xlsx"
