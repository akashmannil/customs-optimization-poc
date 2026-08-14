"""Prompt templates — the clearly-marked model-reasoning integration points.

Tune these when wiring a real model (Qwen via Ollama, or Claude). They are
shared by the Ollama and Anthropic providers; the mock provider ignores them and
uses deterministic parsing instead.

Every builder takes an optional `guidance` fragment: house rules the customs team
authors at runtime (see `rules_admin/guidance.py`). Guidance shapes how documents
are read and how justifications are worded. It never reaches the rules engine, so
it can produce a poor explanation but never a wrong figure.
"""
from __future__ import annotations

import json

# --------------------------------------------------------------------------- #
# Document extraction
# --------------------------------------------------------------------------- #
EXTRACTION_SYSTEM = (
    "You are a customs data-extraction assistant. You read product and shipment "
    "documents and output STRICT JSON only — no prose, no markdown fences. "
    "If a field is unknown, use null. Never guess a duty rate, a tariff item or a "
    "price you cannot see in the text."
)

EXTRACTION_SCHEMA_HINT = {
    "sku": "string or null",
    "description": "string — concise product description",
    "materials": "string or null — primary materials",
    "declared_value": "number or null — per-unit value for duty",
    "weight_kg": "number or null — per-unit weight in kg",
    "unit_count": "integer — quantity, default 1",
    "origin_iso": "2-letter ISO country of origin or null",
    "dest_iso": "2-letter ISO importing country or null — do not guess",
    "province_code": "Canadian province/territory code of release or null (ON, BC, QC ...)",
    "hs_code_guess": "string or null — tariff item ONLY if printed on the document",
}


def _with_guidance(system: str, guidance: str | None) -> str:
    return f"{system}\n\n{guidance}" if guidance else system


def extraction_system(guidance: str | None = None) -> str:
    return _with_guidance(EXTRACTION_SYSTEM, guidance)


def build_extraction_prompt(text: str) -> str:
    schema = json.dumps(EXTRACTION_SCHEMA_HINT, indent=2)
    excerpt = text[:6000]
    return (
        f"Extract the product attributes from the document below into JSON with "
        f"exactly these keys:\n{schema}\n\n"
        f"--- DOCUMENT ---\n{excerpt}\n--- END ---\n\n"
        f"Return ONLY the JSON object."
    )


# --------------------------------------------------------------------------- #
# Justifying a lever
# --------------------------------------------------------------------------- #
EXPLAIN_SYSTEM = (
    "You are a licensed customs broker's assistant. Explain, in 2-3 sentences, "
    "why a proposed customs lever is defensible, citing the provided ruling or "
    "instrument. Name the interpretative rule or the condition of the claim, and "
    "the physical fact about the goods that decides it. Be precise and "
    "conservative. Do NOT state any dollar amounts, duty rates as final numbers, "
    "or savings — those are computed separately by a deterministic rules engine."
)


def explain_system(guidance: str | None = None) -> str:
    return _with_guidance(EXPLAIN_SYSTEM, guidance)


def build_explain_prompt(payload: dict) -> str:
    return (
        "Importing into: "
        f"{payload.get('jurisdiction')}\n\n"
        "Product:\n"
        f"  description: {payload.get('product_description')}\n"
        f"  materials: {payload.get('product_materials')}\n"
        f"  current tariff item: {payload.get('from_hs')}\n\n"
        "Proposed lever:\n"
        f"  lever: {payload.get('lever')}\n"
        f"  proposed tariff item: {payload.get('to_hs')} ({payload.get('to_description')})\n"
        f"  tariff treatment: {payload.get('treatment')}\n"
        f"  required origin proof: {payload.get('proof_document')}\n"
        f"  basis: {payload.get('rationale')}\n"
        f"  supporting ruling: {payload.get('citation')}\n"
        f"  origin country: {payload.get('origin_iso')}\n"
        f"  trade agreement: {payload.get('agreement')}\n\n"
        "Write the justification now."
    )


# --------------------------------------------------------------------------- #
# Rule ingestion — reading a customs instrument into structured proposals
# --------------------------------------------------------------------------- #
RULE_INGEST_SYSTEM = (
    "You read customs instruments — tariff editions, surtax orders, SIMA "
    "findings, remission orders, tax notices — and convert them into STRICT JSON "
    "proposals for a rules database. Output JSON only: no prose, no markdown "
    "fences.\n\n"
    "Hard rules:\n"
    "1. Propose ONLY what the document states. Never infer a rate, a coverage "
    "   scope or a date that is not written down.\n"
    "2. Every proposal MUST quote the exact sentence it came from in "
    "   `source_excerpt`. A proposal whose figure does not appear in its own "
    "   excerpt will be rejected automatically.\n"
    "3. Read the coming-into-force date from the instrument. If none is stated, "
    "   set effective_from to null rather than assuming today.\n"
    "4. A surtax or trade-remedy finding is NOT a change to the tariff schedule "
    "   rate. Propose it as a trade_measure with its own authority reference.\n"
    "5. Express rates exactly as the document writes them (e.g. \"7.5%\"). Do not "
    "   convert them.\n"
    "6. You are proposing, not deciding. Every proposal is reviewed by a person "
    "   before it can affect any duty figure."
)

RULE_TARGETS_HINT = {
    "tariff_rate": {
        "jurisdiction_iso": "CA or US", "hs_code": "10-digit tariff item",
        "treatment_code": "MFN, GPT, LDCT, UST, MXT, CEUT, UKT, CPTPT, KRT, CIAT, GT",
        "ad_valorem": "rate as written, e.g. '6.5%'",
        "specific_rate": "per-unit amount or 0",
        "effective_from": "YYYY-MM-DD or null",
    },
    "trade_measure": {
        "jurisdiction_iso": "CA or US",
        "kind": "surtax | sima_ad | sima_cvd | section_301 | safeguard",
        "name": "the instrument's own title", "authority_ref": "SOR/ number or case number",
        "origin_iso": "2-letter country the measure targets",
        "hs_prefix": "the coverage prefix, e.g. '7208.51' or '72'",
        "ad_valorem": "rate as written", "survives_preference": "true unless stated otherwise",
        "remission_available": "true only if a remission framework is described",
        "effective_from": "YYYY-MM-DD or null",
    },
    "tax_rate": {
        "jurisdiction_iso": "CA or US", "region_code": "FED or a province code",
        "region_name": "human-readable region", "kind": "gst | hst | pst | qst | mpf | hmf",
        "rate": "rate as written", "recoverable": "true for GST/HST",
        "effective_from": "YYYY-MM-DD or null",
    },
    "treatment_eligibility": {
        "jurisdiction_iso": "CA or US", "treatment_code": "the column",
        "country_iso": "2-letter beneficiary",
        "effective_from": "YYYY-MM-DD or null",
        "effective_to": "YYYY-MM-DD when a beneficiary is withdrawn, else null",
    },
    "hs_code": {
        "jurisdiction_iso": "CA or US", "code": "10-digit tariff item",
        "description": "the item's legal text", "chapter": "2-digit", "uom": "unit of measure",
    },
    "alt_classification": {
        "jurisdiction_iso": "CA or US", "from_code": "item commonly used",
        "to_code": "item the instrument says is correct",
        "rationale": "the interpretative basis", "ruling_id": "if the instrument is a ruling",
    },
    "ruling": {
        "id": "the ruling's own identifier", "jurisdiction_iso": "CA or US",
        "citation": "full citation",
        "ruling_kind": "advance_ruling | national_customs_ruling | tribunal | "
                       "classification_opinion",
        "ruling_text": "the operative holding", "hs_code": "the item it supports",
        "issued_on": "YYYY-MM-DD or null",
    },
}


def rule_ingest_system(guidance: str | None = None) -> str:
    return _with_guidance(RULE_INGEST_SYSTEM, guidance)


def build_rule_ingest_prompt(text: str, context: dict | None = None) -> str:
    context = context or {}
    targets = json.dumps(RULE_TARGETS_HINT, indent=2)
    known = context.get("known_items")
    known_block = (
        f"\nTariff items already in the database for this jurisdiction "
        f"(propose a new hs_code first if you need one that is not listed):\n"
        f"{', '.join(known[:120])}\n"
        if known else ""
    )
    return (
        "Convert the customs instrument below into rule-change proposals.\n\n"
        "Return a JSON object of the form:\n"
        '{"proposals": [{"target": "<one of the targets below>", '
        '"operation": "upsert" or "close", "payload": {...}, '
        '"rationale": "one sentence on what this change does", '
        '"source_excerpt": "the exact sentence from the document"}]}\n\n'
        f"Target payload shapes:\n{targets}\n"
        f"\nDefault jurisdiction if the document does not say: "
        f"{context.get('jurisdiction') or 'CA'}\n"
        f"{known_block}"
        f"\n--- INSTRUMENT ---\n{text[:16000]}\n--- END ---\n\n"
        "Return ONLY the JSON object. If the document contains no rule changes, "
        'return {"proposals": []}.'
    )
