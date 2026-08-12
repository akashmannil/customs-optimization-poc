"""Stage 2 — parse uploaded documents into raw text.

PDF via PyMuPDF, XLSX via openpyxl, CSV/text decoded directly. OCR fallback for
scanned PDFs is a marked integration point (Tesseract/PaddleOCR per the plan) and
is intentionally left out of the POC core.
"""
from __future__ import annotations

import csv
import io

try:  # PyMuPDF exposes both names across versions
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    import pymupdf as fitz  # type: ignore

from openpyxl import load_workbook


def _parse_pdf(data: bytes) -> str:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        parts = [page.get_text("text") for page in doc]
    finally:
        doc.close()
    text = "\n".join(parts).strip()
    # If a PDF yields no extractable text it is likely scanned -> OCR fallback.
    return text or "[scanned PDF — OCR fallback not implemented in POC]"


def _parse_xlsx(data: bytes) -> str:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    lines: list[str] = []
    for ws in wb.worksheets:
        lines.append(f"# Sheet: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) for c in row if c is not None]
            if cells:
                lines.append("\t".join(cells))
    wb.close()
    return "\n".join(lines).strip()


def _parse_csv(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    return "\n".join("\t".join(row) for row in reader).strip()


def parse_upload(filename: str, content_type: str | None, data: bytes) -> str:
    name = (filename or "").lower()
    ctype = (content_type or "").lower()
    if name.endswith(".pdf") or "pdf" in ctype:
        return _parse_pdf(data)
    if name.endswith((".xlsx", ".xlsm")) or "spreadsheet" in ctype or "excel" in ctype:
        return _parse_xlsx(data)
    if name.endswith(".csv") or "csv" in ctype:
        return _parse_csv(data)
    return data.decode("utf-8", errors="replace").strip()
