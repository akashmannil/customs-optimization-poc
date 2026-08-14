"""Reading a customs instrument into proposed rule changes.

Three ways a rule source enters the system, in descending order of how much the
operator had to opt in:

  1. **paste** — an admin pastes the text of a bulletin.
  2. **file**  — an admin uploads a PDF/DOCX/CSV, parsed by the same code path
                 as product documents.
  3. **url**   — an admin asks the app to fetch a page. This is the *only*
                 outbound network call the system can make, it is off unless
                 `ALLOW_REMOTE_RULE_FETCH` is set, and the host must be on the
                 allowlist. Local-first is the default, not a mode.

Whichever way it arrives, the text is stored, hashed (so the same bulletin is
never ingested twice), and handed to the configured local model, which proposes
structured changes. Those land in `rule_changes` as `proposed` — validated,
scored, and inert. Nothing reaches a rate table until a human approves it and
the owning version is activated.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from urllib.parse import urlparse

import httpx
from psycopg.rows import dict_row

from ..config import settings
from ..db import connection
from ..llm import get_llm
from ..pipeline.parse import parse_upload
from . import guidance, registry

_TAG = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_MARKUP = re.compile(r"<[^>]+>")
_BLANK = re.compile(r"\n{3,}")


def checksum(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _strip_html(raw: str) -> str:
    text = _TAG.sub(" ", raw)
    text = _MARKUP.sub("\n", text)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">").replace("&#39;", "'"))
    lines = [ln.strip() for ln in text.splitlines()]
    return _BLANK.sub("\n\n", "\n".join(ln for ln in lines if ln))


class RemoteFetchDisabled(RuntimeError):
    pass


async def fetch_url(url: str) -> str:
    """Fetch a rule source over the network — deliberately hard to do by accident.

    Refuses unless the operator has turned remote fetching on and the host is on
    the allowlist, so a pasted URL can never quietly exfiltrate a request to an
    arbitrary destination.
    """
    if not settings.allow_remote_rule_fetch:
        raise RemoteFetchDisabled(
            "Remote rule fetching is disabled. Set ALLOW_REMOTE_RULE_FETCH=true to "
            "allow it, or paste/upload the instrument instead."
        )
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise RemoteFetchDisabled(f"Unsupported URL scheme '{parsed.scheme}'.")
    host = (parsed.hostname or "").lower()
    allowed = settings.fetch_allowlist
    if not any(host == a or host.endswith("." + a) for a in allowed):
        raise RemoteFetchDisabled(
            f"Host '{host}' is not on the rule-source allowlist "
            f"({', '.join(allowed)}). Add it to REMOTE_RULE_FETCH_ALLOWLIST."
        )
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        response = await client.get(url, headers={"User-Agent": "customs-poc/rule-ingest"})
        response.raise_for_status()
        body = response.text
    return _strip_html(body) if "html" in response.headers.get("content-type", "") else body


async def _known_items(conn, jurisdiction: str | None) -> list[str]:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT code FROM hs_codes WHERE jurisdiction_iso = %s ORDER BY code",
            (jurisdiction or settings.default_jurisdiction,),
        )
        return [r["code"] for r in await cur.fetchall()]


async def _existing_ingestion(conn, digest: str) -> dict | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM rule_ingestions WHERE checksum = %s", (digest,))
        return await cur.fetchone()


async def ingest(
    title: str,
    text: str,
    source_kind: str,
    source_ref: str | None = None,
    jurisdiction: str | None = None,
    created_by: str = "admin",
    version_label: str | None = None,
    effective_from: date | None = None,
) -> dict:
    """Store a rule source, have the local model propose changes, validate them.

    Returns the ingestion row, the draft version the proposals hang off, and the
    proposals themselves — every one still `proposed`, none of them in force.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("The rule source is empty — nothing to read.")
    truncated = len(text) > settings.rule_ingest_max_chars
    text = text[: settings.rule_ingest_max_chars]
    digest = checksum(text)
    jur = jurisdiction or settings.default_jurisdiction

    async with connection() as conn:
        seen = await _existing_ingestion(conn, digest)
        if seen:
            return {
                "ingestion": seen, "version": None, "proposals": [],
                "duplicate": True,
                "message": "This exact source has already been ingested "
                           f"(ingestion #{seen['id']}). Nothing re-read.",
            }
        known = await _known_items(conn, jur)

    # Create the draft version the proposals will hang off.
    label = version_label or f"{jur}-INGEST-{date.today().isoformat()}-{digest[:6]}"
    version = await registry.create_version({
        "label": label,
        "jurisdiction_iso": jur,
        "title": title,
        "source_kind": source_kind if source_kind in ("document", "url") else "document",
        "source_ref": source_ref,
        "effective_from": effective_from or date.today(),
        "notes": "Draft created by rule ingestion. No change is in force until it is "
                 "approved and the version is activated.",
        "created_by": created_by,
    })

    llm = get_llm()
    steering = await guidance.for_prompt("rule_ingest", jur)
    error = None
    proposals: list[dict] = []
    try:
        proposals = await llm.propose_rules(
            text, {"jurisdiction": jur, "known_items": known}, steering
        )
    except Exception as exc:  # a model failure must not lose the source text
        error = f"{type(exc).__name__}: {exc}"

    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO rule_ingestions "
            "(title, source_kind, source_ref, jurisdiction_iso, raw_text, checksum, "
            " version_id, status, error, llm_provider, llm_model, created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (title, source_kind, source_ref, jur, text, digest, version["id"],
             "error" if error else "proposed", error,
             settings.llm_provider, settings.llm_model, created_by),
        )
        ingestion = await cur.fetchone()

    stored = []
    for p in proposals:
        try:
            stored.append(await registry.add_change(
                version_id=version["id"],
                target=p.get("target", ""),
                payload=p.get("payload") or {},
                operation=p.get("operation") or "upsert",
                rationale=p.get("rationale"),
                source_excerpt=p.get("source_excerpt"),
                ingestion_id=ingestion["id"],
            ))
        except Exception as exc:
            # A proposal we cannot even store is reported, not silently dropped.
            stored.append({"error": f"{type(exc).__name__}: {exc}", "proposal": p})

    grounded = sum(1 for s in stored
                   if isinstance(s.get("validation"), dict)
                   and (s["validation"].get("grounding") or {}).get("grounded"))
    return {
        "ingestion": ingestion,
        "version": version,
        "proposals": stored,
        "duplicate": False,
        "truncated": truncated,
        "summary": {
            "proposed": len(stored),
            "grounded": grounded,
            "needs_attention": len(stored) - grounded,
        },
        "message": (
            f"Read {len(stored)} proposed change(s) into draft version "
            f"{version['label']}. Nothing is in force until each is approved and the "
            f"version is activated."
        ),
    }


async def ingest_upload(title: str, filename: str, content_type: str | None,
                        data: bytes, jurisdiction: str | None = None,
                        created_by: str = "admin",
                        effective_from: date | None = None) -> dict:
    """Same path, from an uploaded instrument. Reuses the document parser."""
    text = parse_upload(filename, content_type, data)
    return await ingest(
        title=title or filename, text=text, source_kind="file", source_ref=filename,
        jurisdiction=jurisdiction, created_by=created_by, effective_from=effective_from,
    )


async def list_ingestions(limit: int = 50) -> list[dict]:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT i.id, i.title, i.source_kind, i.source_ref, i.jurisdiction_iso, "
            "       i.checksum, i.version_id, i.status, i.error, i.llm_provider, "
            "       i.llm_model, i.created_by, i.created_at, "
            "       length(i.raw_text) AS text_length, v.label AS version_label, "
            "       v.status AS version_status, "
            "       (SELECT count(*) FROM rule_changes c WHERE c.ingestion_id = i.id) "
            "         AS proposal_count "
            "FROM rule_ingestions i LEFT JOIN rule_versions v ON i.version_id = v.id "
            "ORDER BY i.created_at DESC LIMIT %s",
            (limit,),
        )
        return await cur.fetchall()


async def get_ingestion(ingestion_id: int) -> dict | None:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM rule_ingestions WHERE id = %s", (ingestion_id,))
        row = await cur.fetchone()
        if not row:
            return None
        await cur.execute(
            "SELECT * FROM rule_changes WHERE ingestion_id = %s ORDER BY id",
            (ingestion_id,),
        )
        row["proposals"] = await cur.fetchall()
    return row
