"""Shared Excel (.xlsx) & CSV tabular import/export helpers."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

from fastapi import Request
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.core.exceptions import AppError

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"

_SHEET_INVALID_RE = re.compile(r"[\\/*?:\[\]]+")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def is_english_request(request: Request | None) -> bool:
    if request is None:
        return False
    lang = (request.headers.get("accept-language") or "").strip().lower()
    return lang.startswith("en")


def sanitize_sheet_title(sheet_title: str, default: str = "Sheet1") -> str:
    """Strip openpyxl-forbidden characters (\\ / * ? : [ ]) and clamp to 31 chars."""
    cleaned = _SHEET_INVALID_RE.sub("_", (sheet_title or "").strip()).strip("'")
    cleaned = cleaned[:31].strip().strip("'").strip()
    return cleaned or default


def sanitize_tabular_cell(value: Any) -> Any:
    """Prevent CSV/Excel formula injection (CWE-1236) while preserving numeric types."""
    if not isinstance(value, str):
        return value
    if value and (value[0] in _FORMULA_PREFIXES or value.lstrip(" ").startswith(_FORMULA_PREFIXES)):
        return f"'{value}"
    return value


def build_content_disposition(disposition: str, filename: str, fallback: str = "download") -> str:
    """Build RFC 5987 Content-Disposition header safe for ASCII latin-1 and Unicode filenames."""
    clean_name = re.sub(r"[\r\n\"\\]+", "_", (filename or "").strip()) or fallback
    ascii_fallback = re.sub(r"[^\x20-\x7e]+", "_", clean_name).strip("._ ")
    if not ascii_fallback or ascii_fallback.startswith("."):
        ascii_fallback = fallback
    encoded = quote(clean_name, safe="")
    return f'{disposition}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'


def build_csv_bytes(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Build UTF-8 BOM CSV bytes with formula-injection neutralization."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([sanitize_tabular_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_tabular_cell(v) for v in row])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


def build_xlsx_bytes(sheet_title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Create a styled .xlsx workbook in memory with frozen header row and auto-sized columns."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = sanitize_sheet_title(sheet_title)

    header_fill = PatternFill(start_color="EEF2FF", end_color="EEF2FF", fill_type="solid")
    header_font = Font(name="Arial", size=11, bold=True, color="1E293B")
    body_font = Font(name="Arial", size=11, color="0F172A")

    safe_headers = [sanitize_tabular_cell(h) for h in headers]
    ws.append(safe_headers)
    col_widths = [len(str(h)) * 2 + 4 for h in safe_headers]

    for col_idx in range(1, len(safe_headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in rows:
        safe_row = [sanitize_tabular_cell(v) for v in row]
        ws.append(safe_row)
        for idx, val in enumerate(safe_row):
            if idx < len(col_widths):
                text_len = len(str(val if val is not None else ""))
                est_width = min(max(text_len * 1.4 + 4, 10), 42)
                if est_width > col_widths[idx]:
                    col_widths[idx] = int(est_width)

    for row_cells in ws.iter_rows(min_row=2):
        for cell in row_cells:
            cell.font = body_font
            cell.alignment = Alignment(vertical="center")

    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = max(10, min(width, 44))

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _is_xlsx_payload(raw_bytes: bytes, filename: str | None) -> bool:
    if filename and filename.lower().endswith(".xlsx"):
        return True
    return raw_bytes.startswith(b"PK\x03\x04")


def parse_tabular_upload(
    raw_bytes: bytes,
    filename: str | None = None,
    *,
    max_rows: int = 5000,
    max_cols: int = 50,
) -> list[dict[str, str]]:
    """Parse uploaded .xlsx or .csv bytes into normalized list[dict[str, str]] with strict row/col caps."""
    if _is_xlsx_payload(raw_bytes, filename):
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            ws = wb.active
            if ws is None:
                return []
            row_iter = ws.iter_rows(values_only=True)
            header_row = next(row_iter, None)
            if not header_row:
                return []
            if len(header_row) > max_cols:
                raise AppError("VALIDATION_ERROR", f"导入表格列数超过上限（最多 {max_cols} 列）", status_code=422)
            headers = [str(h).strip() if h is not None else "" for h in header_row]
            records: list[dict[str, str]] = []
            for values in row_iter:
                if values is None or all(v is None or str(v).strip() == "" for v in values):
                    continue
                if len(values) > max_cols:
                    raise AppError("VALIDATION_ERROR", f"导入表格列数超过上限（最多 {max_cols} 列）", status_code=422)
                if len(records) >= max_rows:
                    raise AppError("VALIDATION_ERROR", f"导入表格行数超过上限（最多 {max_rows} 行）", status_code=422)
                record: dict[str, str] = {}
                for idx, header in enumerate(headers):
                    if not header:
                        continue
                    cell_val: Any = values[idx] if idx < len(values) else None
                    if cell_val is None:
                        record[header] = ""
                    elif isinstance(cell_val, float) and cell_val.is_integer():
                        record[header] = str(int(cell_val))
                    else:
                        record[header] = str(cell_val).strip()
                records.append(record)
            return records
        finally:
            wb.close()

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("gbk", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames and len(reader.fieldnames) > max_cols:
        raise AppError("VALIDATION_ERROR", f"导入表格列数超过上限（最多 {max_cols} 列）", status_code=422)
    records = []
    for row in reader:
        extra = row.get(None)
        if extra:
            col_count = len(reader.fieldnames or []) + (len(extra) if isinstance(extra, list) else 1)
            if col_count > max_cols:
                raise AppError("VALIDATION_ERROR", f"导入表格列数超过上限（最多 {max_cols} 列）", status_code=422)
        if len(records) >= max_rows:
            raise AppError("VALIDATION_ERROR", f"导入表格行数超过上限（最多 {max_rows} 行）", status_code=422)
        records.append(
            {str(k).strip(): (str(v).strip() if v is not None else "") for k, v in row.items() if k is not None}
        )
    return records
