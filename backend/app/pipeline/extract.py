"""Stage 3 — extract structured product fields.

Hybrid: a deterministic regex baseline always runs, then the LLM provider refines
it (the LLM's non-null fields win). With the default mock provider the LLM step is
a no-op, so extraction still works fully offline from the regex baseline.
"""
from __future__ import annotations

import re

from pydantic import ValidationError

from ..llm.base import LLMProvider
from ..models import ExtractedFields

_COUNTRY_NAMES = {
    "united states": "US", "usa": "US", "u.s.": "US", "america": "US",
    "china": "CN", "p.r.c": "CN", "prc": "CN",
    "vietnam": "VN", "viet nam": "VN", "mexico": "MX", "canada": "CA",
    "germany": "DE", "italy": "IT", "india": "IN", "cambodia": "KH",
    "bangladesh": "BD", "united kingdom": "GB", "u.k.": "GB", "britain": "GB",
    "japan": "JP", "korea": "KR", "australia": "AU", "new zealand": "NZ",
    "israel": "IL", "chile": "CL", "taiwan": "TW",
}

# Canadian provinces and territories — the release province decides which
# GST/HST/PST rows apply to the line.
_PROVINCES = {
    "ontario": "ON", "quebec": "QC", "québec": "QC", "british columbia": "BC",
    "alberta": "AB", "manitoba": "MB", "saskatchewan": "SK", "nova scotia": "NS",
    "new brunswick": "NB", "newfoundland": "NL", "prince edward island": "PE",
    "northwest territories": "NT", "nunavut": "NU", "yukon": "YT",
}

# Every label→value pattern is anchored to a single line. Documents are parsed
# into label/value lines (CSV and XLSX become tab-separated), so a pattern that
# can cross a newline will happily pair a label on one row with a number on the
# next — which is how a "Field,Value" header once turned a $245.00 declared value
# into 32. A wrong value for duty makes every figure downstream wrong, silently.
_SEP = r"[^\S\n]*[:#\t]?[^\S\n]*"      # optional label separator, never a newline
_GAP = r"[^\n\d]{0,12}"                # slack between label and number, same line

# Ordered most specific first: "declared value" beats a bare "value".
_VALUE_PATTERNS = [
    re.compile(rf"declared\s+value{_GAP}\$?[^\S\n]*([\d,]+(?:\.\d+)?)", re.IGNORECASE),
    re.compile(rf"value\s+for\s+duty{_GAP}\$?[^\S\n]*([\d,]+(?:\.\d+)?)", re.IGNORECASE),
    re.compile(rf"unit\s*price{_GAP}\$?[^\S\n]*([\d,]+(?:\.\d+)?)", re.IGNORECASE),
    re.compile(rf"(?:price|fob|value){_GAP}\$?[^\S\n]*([\d,]+(?:\.\d+)?)", re.IGNORECASE),
]
_RE_WEIGHT = re.compile(r"([\d.]+)\s*(?:kg|kgs|kilograms?)\b", re.IGNORECASE)
_RE_SKU = re.compile(
    rf"(?:sku|item\s*(?:no\.?|number|#)|model|part\s*(?:no\.?|number)){_SEP}"
    r"([A-Za-z0-9][A-Za-z0-9\-_/]{2,})",
    re.IGNORECASE,
)
# Canadian tariff items and HTSUS lines are both 10 digits, usually written
# 1234.56.78.90; the 8- and 6-digit forms still appear on commercial documents.
_RE_HS = re.compile(r"\b(\d{4}\.\d{2}(?:\.\d{2}(?:\.\d{2})?)?)\b")
_RE_PROVINCE = re.compile(
    rf"(?:province|deliver(?:y|ed)?\s+to|release[d]?\s+(?:in|at)|ship\s+to){_SEP}"
    r"([^\n]{2,40})",
    re.IGNORECASE,
)
_RE_DEST = re.compile(
    rf"(?:country\s+of\s+(?:destination|import)|destination|import(?:ed)?\s+into){_SEP}"
    r"([^\n]{2,40})",
    re.IGNORECASE,
)
_RE_QTY = re.compile(rf"(?:qty|quantity|units?|pairs?|pcs){_SEP}([\d,]+)", re.IGNORECASE)
_RE_ORIGIN = re.compile(
    rf"(?:country\s+of\s+origin|origin|made\s+in){_SEP}([^\n]{{2,40}})",
    re.IGNORECASE,
)
# A leading field label is part of the form, not the goods. CSV and XLSX parse to
# tab-separated pairs, so the separator may be a tab rather than a colon.
_RE_LABEL = re.compile(
    r"^(?:description|goods|product|item|commodity|desc)[^\S\n]*[:\-\t][^\S\n]*",
    re.IGNORECASE,
)
_RE_MATERIALS = re.compile(
    rf"(?:materials?|composition|made\s+of|fabric){_SEP}([A-Za-z0-9 ,/%\-]{{3,80}})",
    re.IGNORECASE,
)
# Header rows like "Field,Value" are structure, not data — dropping them stops a
# bare "Value" label from pairing with the next line's number.
_RE_HEADER_ROW = re.compile(r"^\s*(?:field|attribute|key|label)\s*\t", re.IGNORECASE)


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _to_iso(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip().lower()
    if len(raw) == 2 and raw.upper().isalpha():
        return raw.upper()
    for name, iso in _COUNTRY_NAMES.items():
        if name in raw:
            return iso
    return None


def heuristic_fields(text: str) -> dict:
    """Deterministic best-effort extraction from raw text."""
    lines = [ln for ln in (text or "").splitlines() if not _RE_HEADER_ROW.match(ln)]
    text = "\n".join(lines)

    out: dict = {}
    if m := _RE_SKU.search(text):
        out["sku"] = m.group(1).strip()
    for pattern in _VALUE_PATTERNS:
        # Most specific label wins: "declared value" before a bare "value".
        if m := pattern.search(text):
            out["declared_value"] = _num(m.group(1))
            break
    if m := _RE_WEIGHT.search(text):
        out["weight_kg"] = float(m.group(1))
    if m := _RE_QTY.search(text):
        out["unit_count"] = int(_num(m.group(1)))
    if m := _RE_HS.search(text):
        out["hs_code_guess"] = m.group(1)
    if m := _RE_ORIGIN.search(text):
        iso = _to_iso(m.group(1))
        if iso:
            out["origin_iso"] = iso
    if m := _RE_DEST.search(text):
        iso = _to_iso(m.group(1))
        if iso:
            out["dest_iso"] = iso
    if m := _RE_PROVINCE.search(text):
        raw = m.group(1).strip().lower()
        for name, code in _PROVINCES.items():
            if name in raw:
                out["province_code"] = code
                break
        else:
            token = raw.split()[0].upper().strip(".,")
            if token in set(_PROVINCES.values()):
                out["province_code"] = token
    if m := _RE_MATERIALS.search(text):
        out["materials"] = m.group(1).strip()

    # Description: first substantial line, else a trimmed excerpt. A leading
    # field label ("Description:", "Goods:") is part of the form, not of the
    # goods — carrying it through would poison the embedding used for retrieval.
    for line in (ln.strip() for ln in text.splitlines()):
        if len(line) >= 12 and not line.startswith("#"):
            out["description"] = _RE_LABEL.sub("", line, count=1).strip()[:300]
            break
    out.setdefault("description", text.strip()[:300] or None)
    return out


def validated_fields(fields: dict) -> dict:
    """Coerce the merged extraction through the ExtractedFields schema, dropping
    any field a model returned with an unusable type/value (e.g. a declared_value
    of "approx $58") instead of letting it 500 at the DB insert."""
    data = dict(fields)
    for _ in range(len(data) + 1):
        try:
            model = ExtractedFields.model_validate(data)
            return model.model_dump(exclude_none=True)
        except ValidationError as exc:
            bad = {err["loc"][0] for err in exc.errors() if err["loc"]}
            if not bad:
                return {}
            for key in bad:
                data.pop(key, None)
    return {}


async def extract_fields(text: str, llm: LLMProvider, guidance: str = "") -> dict:
    """Regex baseline overlaid with the LLM's structured extraction; the merge is
    schema-validated before anything touches the database.

    `guidance` is the customs team's runtime steering for the extraction task —
    it changes how the document is read, never what happens to the result.
    """
    fields = heuristic_fields(text)
    try:
        llm_fields = await llm.extract(text, guidance)
    except Exception:  # never let a model error break ingestion
        llm_fields = {}
    for k, v in (llm_fields or {}).items():
        if v is not None:
            fields[k] = v
    if fields.get("origin_iso"):
        fields["origin_iso"] = _to_iso(str(fields["origin_iso"])) or fields["origin_iso"]
    return validated_fields(fields)
