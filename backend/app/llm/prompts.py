"""Prompt templates — the clearly-marked model-reasoning integration points.

Tune these when wiring a real model (Qwen via Ollama, or Claude). They are
shared by the Ollama and Anthropic providers; the mock provider ignores them.
"""
from __future__ import annotations

import json

EXTRACTION_SYSTEM = (
    "You are a customs data-extraction assistant. You read product and shipment "
    "documents and output STRICT JSON only — no prose, no markdown fences. "
    "If a field is unknown, use null. Never guess a duty rate or a price you "
    "cannot see in the text."
)

EXTRACTION_SCHEMA_HINT = {
    "sku": "string or null",
    "description": "string — concise product description",
    "materials": "string or null — primary materials",
    "declared_value": "number or null — per-unit value",
    "weight_kg": "number or null — per-unit weight in kg",
    "unit_count": "integer — quantity, default 1",
    "origin_iso": "2-letter ISO country of origin or null",
    "dest_iso": "2-letter ISO destination, default 'US'",
    "hs_code_guess": "string or null — current HS/HTS code if stated",
}


def build_extraction_prompt(text: str) -> str:
    schema = json.dumps(EXTRACTION_SCHEMA_HINT, indent=2)
    excerpt = text[:6000]
    return (
        f"Extract the product attributes from the document below into JSON with "
        f"exactly these keys:\n{schema}\n\n"
        f"--- DOCUMENT ---\n{excerpt}\n--- END ---\n\n"
        f"Return ONLY the JSON object."
    )


EXPLAIN_SYSTEM = (
    "You are a licensed customs broker's assistant. Explain, in 2-3 sentences, "
    "why a proposed customs lever is defensible, citing the provided ruling. "
    "Be precise and conservative. Do NOT state any dollar amounts, duty rates as "
    "final numbers, or savings — those are computed separately by a rules engine."
)


def build_explain_prompt(payload: dict) -> str:
    return (
        "Product:\n"
        f"  description: {payload.get('product_description')}\n"
        f"  materials: {payload.get('product_materials')}\n"
        f"  current HS: {payload.get('from_hs')}\n\n"
        "Proposed lever:\n"
        f"  lever: {payload.get('lever')}\n"
        f"  proposed HS: {payload.get('to_hs')} ({payload.get('to_description')})\n"
        f"  basis: {payload.get('rationale')}\n"
        f"  supporting ruling: {payload.get('citation')}\n"
        f"  origin country: {payload.get('origin_iso')}\n"
        f"  trade agreement: {payload.get('agreement')}\n\n"
        "Write the justification now."
    )
