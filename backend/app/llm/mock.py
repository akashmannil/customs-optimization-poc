"""Deterministic, dependency-free providers.

Default for the POC so the entire pipeline — including the rule-update layer —
runs offline with zero model setup.

- MockEmbedder: hashed bag-of-words (+ 5-char stems to bridge simple plurals)
  projected into EMBED_DIM and L2-normalized. Cosine similarity reflects shared
  vocabulary — enough for retrieval demos.
- MockLLM.extract: defers to the pipeline's regex baseline ({}).
- MockLLM.explain: templated from the candidate's own ruling/rationale.
- MockLLM.propose_rules: a real sentence-level parser for customs instruments,
  not a stub. It reads surtax orders, SIMA findings, tariff-rate changes, tax
  notices and beneficiary withdrawals, and — like a language model would — quotes
  the sentence each proposal came from, so the grounding check in
  `rules_admin/schemas.py` is exercised end to end offline.
"""
from __future__ import annotations

import hashlib
import math
import re
from datetime import date

from ..config import settings

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    toks: list[str] = []
    for w in _WORD.findall((text or "").lower()):
        if len(w) < 2:
            continue
        toks.append(w)
        if len(w) > 5:  # crude stem to bridge monitor/monitors, computer/computers
            toks.append(w[:5])
    return toks


class MockEmbedder:
    def __init__(self, dim: int | None = None) -> None:
        self.dim = dim or settings.embed_dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for tok in _tokens(text):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if (h >> 8) & 1 else -1.0
            v[idx] += sign
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    async def embed_one(self, text: str) -> list[float]:
        return self._vec(text)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


# --------------------------------------------------------------------------- #
# Instrument parsing
# --------------------------------------------------------------------------- #
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_WRAP = re.compile(r"\n")
_SENTENCE = re.compile(r"(?<=[.;:])\s+")


def _sentences(text: str) -> list[tuple[str, str]]:
    """Split into (sentence, containing paragraph) after un-wrapping.

    Two properties matter here:

    * Instruments are wrapped at ~80 columns, which routinely puts the effective
      date and the rate it applies to on different physical lines. Splitting on
      newlines would separate them and produce undated proposals, so paragraphs
      are rejoined first and only sentence punctuation ends a segment.

    * Qualifiers travel in neighbouring sentences — "A remission framework is
      available", "The surtax does not survive a preference claim" — so each
      sentence keeps a handle on its paragraph for those flags.
    """
    out: list[tuple[str, str]] = []
    for para in _PARAGRAPH_BREAK.split(text or ""):
        unwrapped = " ".join(_WRAP.sub(" ", para).split())
        for sentence in _SENTENCE.split(unwrapped):
            if sentence:
                out.append((sentence, unwrapped))
    return out
_RATE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|per\s*cent|percent)", re.IGNORECASE)
_ITEM = re.compile(r"\b(\d{4}\.\d{2}\.\d{2}\.\d{2})\b")
_PREFIX = re.compile(
    r"\b(?:heading|subheading|tariff\s+item|item|chapter)\s+(\d{2}(?:\d{2})?(?:\.\d{2})*)",
    re.IGNORECASE,
)
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_LONG_DATE = re.compile(
    r"\b(?:(\d{1,2})\s+)?(january|february|march|april|may|june|july|august|september|"
    r"october|november|december)\s+(?:(\d{1,2}),?\s+)?(\d{4})\b",
    re.IGNORECASE,
)
_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}

_COUNTRIES = {
    "china": "CN", "chinese": "CN", "vietnam": "VN", "vietnamese": "VN",
    "india": "IN", "indian": "IN", "mexico": "MX", "mexican": "MX",
    "united states": "US", "cambodia": "KH", "bangladesh": "BD",
    "germany": "DE", "italy": "IT", "united kingdom": "GB", "japan": "JP",
    "korea": "KR", "taiwan": "TW", "israel": "IL", "chile": "CL",
    "australia": "AU", "new zealand": "NZ",
}

_TREATMENTS = [
    ("most-favoured-nation", "MFN"), ("most favoured nation", "MFN"), ("mfn", "MFN"),
    ("general preferential tariff plus", "GPT"),
    ("general preferential tariff", "GPT"), ("gpt", "GPT"),
    ("least developed country tariff", "LDCT"), ("ldct", "LDCT"),
    ("united states tariff", "UST"), ("ust", "UST"),
    ("mexico tariff", "MXT"), ("mxt", "MXT"),
    ("canada–european union tariff", "CEUT"), ("canada-european union tariff", "CEUT"),
    ("ceut", "CEUT"), ("cptpp", "CPTPT"), ("cptpt", "CPTPT"),
    ("united kingdom tariff", "UKT"), ("ukt", "UKT"),
    ("korea tariff", "KRT"), ("krt", "KRT"),
    ("general tariff", "GT"),
]

_PROVINCES = {
    "ontario": ("ON", "Ontario"), "quebec": ("QC", "Quebec"),
    "british columbia": ("BC", "British Columbia"), "alberta": ("AB", "Alberta"),
    "manitoba": ("MB", "Manitoba"), "saskatchewan": ("SK", "Saskatchewan"),
    "nova scotia": ("NS", "Nova Scotia"), "new brunswick": ("NB", "New Brunswick"),
    "newfoundland": ("NL", "Newfoundland and Labrador"),
    "prince edward island": ("PE", "Prince Edward Island"),
}

_MEASURE_KINDS = [
    ("countervailing", "sima_cvd"),
    ("anti-dumping", "sima_ad"), ("antidumping", "sima_ad"), ("dumping", "sima_ad"),
    ("section 301", "section_301"),
    ("safeguard", "safeguard"),
    ("surtax", "surtax"),
]

_AUTHORITY = re.compile(
    r"\b((?:SOR|SI)/\d{4}-[\w\-]+|(?:CITT\s+)?(?:NQ|AP|RR)-\d{4}-[\w\-]+|"
    r"(?:AD|CV)-\d{3,5}|99\d{2}\.\d{2}\.\d{2})\b",
    re.IGNORECASE,
)


def _find_date(text: str) -> str | None:
    if m := _ISO_DATE.search(text):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    if m := _LONG_DATE.search(text):
        day = m.group(1) or m.group(3) or "1"
        month = _MONTHS[m.group(2).lower()]
        year = m.group(4)
        try:
            return date(int(year), month, int(day)).isoformat()
        except ValueError:
            return None
    return None


def _find_country(text: str) -> str | None:
    low = text.lower()
    for name, iso in _COUNTRIES.items():
        if name in low:
            return iso
    return None


def _find_treatment(text: str) -> str | None:
    low = text.lower()
    for name, code in _TREATMENTS:
        if re.search(rf"\b{re.escape(name)}\b", low):
            return code
    return None


def _find_kind(text: str) -> str | None:
    low = text.lower()
    for name, kind in _MEASURE_KINDS:
        if name in low:
            return kind
    return None


def _clip(sentence: str) -> str:
    s = " ".join(sentence.split())
    return s[:400]


class MockLLM:
    async def extract(self, text: str, guidance: str = "") -> dict:
        # Defer to the deterministic heuristic baseline in the pipeline.
        return {}

    async def explain(self, payload: dict, guidance: str = "") -> str:
        lever = payload.get("lever")
        if lever == "tariff_treatment_claim":
            proof = payload.get("proof_document")
            return (
                f"Goods originating in {payload.get('origin_iso')} may claim the "
                f"{payload.get('treatment') or payload.get('to_description')} column"
                + (f" under {payload.get('agreement')}" if payload.get("agreement") else "")
                + ". The claim depends on the goods meeting the agreement's rule of origin "
                + (f"and on the importer holding a {proof}" if proof
                   else "and on the required proof of origin being on file")
                + ", and on the goods being shipped directly to the destination."
            )
        if lever in ("duty_relief_program", "duty_drawback", "bonded_warehouse_deferral",
                     "surtax_remission"):
            return (
                f"{payload.get('to_description')} may apply to this line. Eligibility "
                f"depends on the programme's own conditions — licensing, inventory "
                f"controls and, where applicable, proof of subsequent export — and must "
                f"be confirmed before it is relied on."
            )
        desc = (payload.get("product_description") or "").strip()
        short = (desc[:90] + "…") if len(desc) > 90 else desc
        basis = payload.get("rationale") or ""
        citation = payload.get("citation")
        cite_sentence = f" This is consistent with {citation}." if citation else ""
        return (
            f"The product — {short} — is more specifically described by tariff item "
            f"{payload.get('to_hs')} ({payload.get('to_description')}) than by the "
            f"current item {payload.get('from_hs')}. {basis}{cite_sentence}"
        )

    async def propose_rules(
        self, text: str, context: dict | None = None, guidance: str = ""
    ) -> list[dict]:
        """Parse a customs instrument into rule-change proposals.

        Deliberately conservative: a sentence must carry a rate *and* something to
        attach it to before it becomes a proposal, and the sentence itself is
        quoted so the grounding check can verify the figure came from the text.
        """
        context = context or {}
        default_jur = context.get("jurisdiction") or settings.default_jurisdiction
        known_items = set(context.get("known_items") or [])
        document_date = _find_date(text[:600])
        proposals: list[dict] = []
        seen: set[tuple] = set()

        for raw, paragraph in _sentences(text):
            sentence = raw.strip()
            if len(sentence) < 20:
                continue
            rate_match = _RATE.search(sentence)
            effective = _find_date(sentence) or document_date
            excerpt = _clip(sentence)
            low = sentence.lower()
            # Qualifiers ("a remission framework is available", "does not survive
            # a preference claim") usually sit in a neighbouring sentence.
            context_low = paragraph.lower()

            # --- beneficiary withdrawal / accession -------------------------
            treatment = _find_treatment(sentence)
            country = _find_country(sentence)
            if (treatment and country
                    and re.search(r"withdraw|no longer entitled|ceases to be|graduat", low)):
                key = ("treatment_eligibility", treatment, country)
                if key not in seen:
                    seen.add(key)
                    proposals.append({
                        "target": "treatment_eligibility", "operation": "close",
                        "payload": {
                            "jurisdiction_iso": default_jur, "treatment_code": treatment,
                            "country_iso": country,
                            "effective_from": effective or str(date.today()),
                        },
                        "rationale": f"{country} ceases to be entitled to the {treatment} "
                                     f"column.",
                        "source_excerpt": excerpt,
                    })
                continue

            if not rate_match:
                continue
            rate = f"{rate_match.group(1)}%"

            # --- additional measures (surtax / SIMA / s.301) ----------------
            kind = _find_kind(sentence)
            if kind and country:
                prefix_match = _PREFIX.search(sentence) or _ITEM.search(sentence)
                prefix = prefix_match.group(1) if prefix_match else None
                if prefix:
                    authority = _AUTHORITY.search(sentence) or _AUTHORITY.search(text[:600])
                    key = ("trade_measure", kind, country, prefix)
                    if key not in seen:
                        seen.add(key)
                        proposals.append({
                            "target": "trade_measure", "operation": "upsert",
                            "payload": {
                                "jurisdiction_iso": default_jur, "kind": kind,
                                "name": _clip(sentence)[:120],
                                "authority_ref": authority.group(1) if authority else None,
                                "origin_iso": country, "hs_prefix": prefix,
                                "ad_valorem": rate,
                                # Measures survive a preference claim unless the
                                # instrument says otherwise, which is both the
                                # legal default and the conservative one.
                                "survives_preference": not any(
                                    phrase in context_low for phrase in
                                    ("does not survive", "does not apply where a "
                                     "preferential", "is removed by a claim")
                                ),
                                "remission_available": "remission" in context_low,
                                "effective_from": effective,
                            },
                            "rationale": f"Additional {kind.replace('_', ' ')} duty of {rate} "
                                         f"on goods of {country} under {prefix}.",
                            "source_excerpt": excerpt,
                        })
                    continue

            # --- import taxes ------------------------------------------------
            if re.search(r"\bgst\b|\bhst\b|harmonized sales tax|goods and services tax", low):
                province = next(
                    ((code, name) for key_, (code, name) in _PROVINCES.items()
                     if key_ in low), None
                )
                tax_kind = "hst" if re.search(r"\bhst\b|harmonized", low) else "gst"
                region = province or ("FED", "Federal (GST-only provinces)")
                key = ("tax_rate", region[0], tax_kind)
                if key not in seen:
                    seen.add(key)
                    proposals.append({
                        "target": "tax_rate", "operation": "upsert",
                        "payload": {
                            "jurisdiction_iso": default_jur, "region_code": region[0],
                            "region_name": region[1], "kind": tax_kind, "rate": rate,
                            "basis": "duty_paid_value", "recoverable": True,
                            "effective_from": effective,
                        },
                        "rationale": f"{tax_kind.upper()} of {rate} in {region[1]}.",
                        "source_excerpt": excerpt,
                    })
                continue

            # --- tariff-schedule rates ---------------------------------------
            item = _ITEM.search(sentence)
            if item:
                code = item.group(1)
                column = treatment or "MFN"
                key = ("tariff_rate", code, column)
                if key in seen:
                    continue
                seen.add(key)
                proposal = {
                    "target": "tariff_rate", "operation": "upsert",
                    "payload": {
                        "jurisdiction_iso": default_jur, "hs_code": code,
                        "treatment_code": column, "ad_valorem": rate,
                        "specific_rate": 0, "effective_from": effective,
                    },
                    "rationale": f"{column} rate for {code} set to {rate}.",
                    "source_excerpt": excerpt,
                }
                if known_items and code not in known_items:
                    proposal["rationale"] += (
                        " This item is not yet in the schedule — it must be added before "
                        "the rate can apply."
                    )
                proposals.append(proposal)

        return proposals
