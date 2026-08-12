"""Admin/dev steering for the local model.

House rules and worked examples live in the database, not in the source, so the
customs team can teach the model without a deploy or a retrain. Guidance is
injected into the system prompt at request time, ordered by priority and scoped
to the task (`extraction`, `explain`, `rule_ingest`, `classification`) and
optionally to a jurisdiction.

What guidance deliberately cannot do: it never reaches the rules engine. It
shapes how a document is read and how a justification is worded. Every dollar
figure is still computed from structured data by `rules/`, so a badly-worded
instruction can produce a bad *explanation* — never a bad number.
"""
from __future__ import annotations

from psycopg.rows import dict_row

from ..db import connection

MAX_GUIDANCE_CHARS = 4000


async def list_guidance(scope: str | None = None, jurisdiction: str | None = None,
                        active_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM model_guidance WHERE 1=1"
    params: dict = {}
    if scope:
        sql += " AND scope = %(scope)s"
        params["scope"] = scope
    if jurisdiction:
        sql += " AND (jurisdiction_iso = %(jur)s OR jurisdiction_iso IS NULL)"
        params["jur"] = jurisdiction
    if active_only:
        sql += " AND active"
    sql += " ORDER BY scope, priority, id"
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return await cur.fetchall()


async def create_guidance(payload: dict) -> dict:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO model_guidance "
            "(scope, title, body, jurisdiction_iso, example_input, example_output, "
            " priority, active, created_by) "
            "VALUES (%(scope)s,%(title)s,%(body)s,%(jurisdiction_iso)s,%(example_input)s,"
            "%(example_output)s,%(priority)s,%(active)s,%(created_by)s) RETURNING *",
            payload,
        )
        return await cur.fetchone()


async def update_guidance(guidance_id: int, patch: dict) -> dict | None:
    fields = {k: v for k, v in patch.items() if v is not None}
    if not fields:
        async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM model_guidance WHERE id = %s", (guidance_id,))
            return await cur.fetchone()
    sets = ", ".join(f"{k} = %({k})s" for k in fields)
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"UPDATE model_guidance SET {sets}, updated_at = now() "
            f"WHERE id = %(id)s RETURNING *",
            {**fields, "id": guidance_id},
        )
        return await cur.fetchone()


async def delete_guidance(guidance_id: int) -> bool:
    async with connection() as conn, conn.cursor() as cur:
        await cur.execute("DELETE FROM model_guidance WHERE id = %s", (guidance_id,))
        return cur.rowcount > 0


def render(rows: list[dict]) -> str:
    """Turn guidance rows into a prompt fragment.

    Truncated at a fixed budget: an unbounded, ever-growing system prompt is how
    steering quietly stops working, so the cut is explicit and the lowest-priority
    entries are the ones that fall off.
    """
    if not rows:
        return ""
    parts: list[str] = []
    used = 0
    for row in rows:
        block = f"- {row['title']}: {row['body'].strip()}"
        if row.get("example_input") and row.get("example_output"):
            block += (f"\n  Example input: {row['example_input'].strip()}"
                      f"\n  Expected output: {row['example_output'].strip()}")
        if used + len(block) > MAX_GUIDANCE_CHARS:
            parts.append(f"- (…{len(rows) - len(parts)} further guidance entries omitted; "
                         f"raise their priority to include them)")
            break
        parts.append(block)
        used += len(block)
    return "House rules from the customs team:\n" + "\n".join(parts)


async def for_prompt(scope: str, jurisdiction: str | None = None) -> str:
    """The guidance fragment to inject for a given task."""
    rows = await list_guidance(scope=scope, jurisdiction=jurisdiction, active_only=True)
    return render(rows)
