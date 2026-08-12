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
    "china": "CN", "vietnam": "VN", "mexico": "MX", "canada": "CA",
    "germany": "DE", "india": "IN", "cambodia": "KH",
}

_RE_VALUE = re.compile(
    r"(?:declared\s+value|unit\s*price|value|price|fob)\D{0,12}\$?\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_WEIGHT = re.compile(r"([\d.]+)\s*(?:kg|kgs|kilograms?)", re.IGNORECASE)
_RE_SKU = re.compile(
    r"(?:sku|item\s*(?:no\.?|number|#)|model)\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9\-_/]{2,})",
    re.IGNORECASE,
)
_RE_HS = re.compile(r"\b(\d{4}\.\d{2}\.\d{2})\b")
_RE_QTY = re.compile(r"(?:qty|quantity|units?|pairs?|pcs)\s*[:#]?\s*([\d,]+)", re.IGNORECASE)
_RE_ORIGIN = re.compile(
    r"(?:country\s+of\s+origin|origin|made\s+in)\s*[:\-]?\s*([A-Za-z\.\s]{2,30})",
    re.IGNORECASE,
)
_RE_MATERIALS = re.compile(
    r"(?:materials?|composition|made\s+of|fabric)\s*[:\-]?\s*([A-Za-z0-9 ,/%\-]{3,80})",
    re.IGNORECASE,
)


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
    out: dict = {}
    if m := _RE_SKU.search(text):
        out["sku"] = m.group(1).strip()
    if m := _RE_VALUE.search(text):
        out["declared_value"] = _num(m.group(1))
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
    if m := _RE_MATERIALS.search(text):
        out["materials"] = m.group(1).strip()

    # Description: first substantial line, else a trimmed excerpt.
    for line in (ln.strip() for ln in text.splitlines()):
        if len(line) >= 12 and not line.startswith("#"):
            out["description"] = line[:300]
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


async def extract_fields(text: str, llm: LLMProvider) -> dict:
    """Regex baseline overlaid with the LLM's structured extraction; the merge is
    schema-validated before anything touches the database."""
    fields = heuristic_fields(text)
    try:
        llm_fields = await llm.extract(text)
    except Exception:  # never let a model error break ingestion
        llm_fields = {}
    for k, v in (llm_fields or {}).items():
        if v is not None:
            fields[k] = v
    if fields.get("origin_iso"):
        fields["origin_iso"] = _to_iso(str(fields["origin_iso"])) or fields["origin_iso"]
    return validated_fields(fields)
