# Customs Optimization Engine — POC

Local-first AI that ingests product/shipment documents, recommends customs
duty-saving levers, and models the profit-margin impact for both the customer
and the company. **Core invariant: the LLM reasons and explains, structured
data decides, and the deterministic rules engine computes every dollar figure.**
No LLM output may ever become a duty amount, saving, margin, or confidence score.

## Commands

All commands assume the repo root (`d:\portfolio\poc`) unless noted.

```powershell
docker compose up -d --build                  # DB (Postgres16 + pgvector + Apache AGE)
cd backend
.\.venv\Scripts\python -m app.scripts.setup   # idempotent: embeds, rebuilds graph, optimizes
.\.venv\Scripts\python run.py                 # backend on :8000  (NOT `-m uvicorn` — see Gotchas)
.\.venv\Scripts\python -m pytest -q           # unit tests (no DB needed)
cd ..\frontend
npm run dev                                   # frontend on :5173 (proxies /api -> :8000)
npm run build                                 # tsc --noEmit + vite build (use as typecheck)
```

Schema lives in `db/init/*.sql` and is **baked into the Docker image** — after
editing any init SQL you must `docker compose down -v && docker compose up -d
--build` (destroys data), then re-run `app.scripts.setup`.

## Architecture

```text
frontend/src/            React SPA: Dashboard, Upload, Optimizer (Workbench),
                         ReviewQueue, Products, Plans (finalized), GraphExplorer
backend/app/
  config.py              pydantic-settings; reads .env at repo root
  db.py                  async psycopg pool; every conn gets pgvector + AGE configured
  graph.py               Apache AGE openCypher helpers (see Gotchas)
  llm/                   pluggable providers: mock (default) | ollama | anthropic
    prompts.py           the model-reasoning integration points
  pipeline/
    parse.py             stage 2: PDF/XLSX/CSV -> text (OCR is a marked stub)
    extract.py           stage 3: regex baseline + LLM overlay -> validated_fields()
    retrieve.py          stage 4: pgvector candidates, rates, trade remedies
    orchestrator.py      stages 1-8 wiring; load_scenario() applies overrides;
                         folds remedies into effective rates
    whatif.py            workbench: stateless what_if() + finalize() (plans)
  rules/                 THE TRUST BOUNDARY — deterministic, Decimal-only
    duty.py              duty = value*qty*ad_valorem + qty*specific_per_unit
    margin.py            landed cost, margin, customer/company saving split
    engine.py            evaluate(): duty math + structural confidence + gating
    levers.py            closed catalog of saving levers (plan §8)
  api/                   routers: upload, products, workbench (whatif/finalize),
                         plans (+XLSX export), recommend(+corrections), graph_api,
                         reports, reference
  scripts/setup.py       idempotent ETL: embeddings, graph rebuild, pre-optimization
db/init/                 01 extensions, 02 schema, 03 graph, 04 illustrative seed
```

Retrieval is hybrid by design: **pgvector proposes, the graph confirms.** A
reclassification is only `graph_confirmed` if an `ALT_CLASSIFICATION` edge
exists; semantic-only matches are labeled `SEMANTIC_MATCH` in `graph_path` and
score below the auto-approve threshold.

## Domain rules that must hold

- **Money is `Decimal`, never float.** All duty arithmetic goes through
  `rules/duty.py` (`ROUND_HALF_UP` at cents). Don't re-derive duty in SQL or TS;
  the one sanctioned exception is fetching rate components for
  `reports._portfolio_duty`, which still calls `duty.line_duty`.
- **Effective rate = base ad-valorem + trade-remedy surcharges** (matched by
  origin + HS prefix from `trade_remedies`), plus an optional per-unit
  `specific_rate`. FTA preferential rates replace the *base* rate but never
  remove remedies. The orchestrator folds remedies in *before* the engine sees a
  candidate.
- **Never DELETE recommendations** — mark them `superseded`
  (`corrections` FK-references them, and decision history is the future
  fine-tuning set). All list queries exclude `superseded` by default.
- **Margin model** (`rules/margin.py`): landed = (declared + freight)·qty + duty;
  margin = sell_price·qty − landed. A saving S splits via `customer_share` c into
  a customer price cut (S·c) and company margin uplift (S·(1−c)); the two parts
  must sum exactly to S. `sell_price` may be NULL — margin fields go None, duty
  math still stands.
- **`what_if()` is stateless and LLM-free** — pure rules-engine recomputation so
  the UI can call it per keystroke. LLM rationales are generated only by
  `optimize_product` / `finalize`. **`finalize()` re-derives all figures
  server-side** — client-sent numbers are never trusted; it persists overrides to
  the product, re-links graph edges, writes a `finalized_plans` row (the
  exportable artifact), and refreshes recommendations.
- **LLM extraction output must pass `extract.validated_fields()`** before any DB
  insert; provider `explain()` text must contain no dollar figures.
- Confidence comes only from structural signals (similarity, graph edge, ruling,
  agreement) in `engine.confidence_score` — reproducible regardless of provider.
- Recommendations below `CONFIDENCE_THRESHOLD` (env, default 0.70) route to the
  human review queue; broker decisions append to `corrections`.

## Gotchas (hard-won, do not rediscover)

- **Windows + psycopg async**: requires `SelectorEventLoop`. `run.py` creates it
  explicitly and runs uvicorn's `Server.serve()` on it. `python -m uvicorn` and
  `--reload` will fail with `PoolTimeout` — don't "fix" the README back to them.
- **The pool uses `dict_row`** (`db.py`): every `fetchone()/fetchall()` returns
  dicts. Index rows by column name, never by position.
- **Apache AGE quoting**: cypher must be a dollar-quoted SQL constant. AGE can't
  bind parameters normally, so values are inlined via `graph.cy_lit` and the
  whole query is wrapped in a **random** dollar tag (`run_cypher`) — a fixed tag
  would be injectable from uploaded document text. Keep both properties.
- **AGE result parsing**: returned agtype has `::vertex`/`::edge` suffixes;
  `graph.parse_agtype` strips them. `LOAD 'age'` + `ag_catalog` on the search
  path happen per-connection in `db._configure`.
- **Never `SELECT *` from `products` in API responses** — it ships the 384-dim
  embedding vector. Use the explicit column list in `api/products.py`.
- **psycopg `%` escaping**: literal `%` in SQL (e.g. `LIKE x || '%%'`) must be
  doubled whenever parameters are passed.
- `EMBED_DIM` (env) must match the `VECTOR(384)` columns in `02_schema.sql`;
  changing providers to a different native dim means changing both + DB rebuild.
  The Ollama embedder truncates/pads to `EMBED_DIM` as a lossy fallback.
- **DB host port is 15432** (not 5432/5433): Windows/Hyper-V reserves excluded
  port ranges that often cover ~5400–6500 after a reboot, breaking the bind with
  "access permissions" errors. If the DB won't start, check
  `netsh interface ipv4 show excludedportrange protocol=tcp` before debugging
  anything else, and keep the port outside every listed range.

## Providers

`LLM_PROVIDER` / `EMBED_PROVIDER` env vars select the implementation
(`backend/app/llm/__init__.py`). `mock` is deterministic and fully offline — the
default for dev/demo. `ollama` is the local-inference path (cross-platform
stand-in for the plan's MLX). `anthropic` uses the Claude API (`claude-opus-4-8`)
for benchmarking only — it is *not* local-first. New providers implement the two
protocols in `llm/base.py` (`extract`, `explain`) — note neither returns numbers.

## Data honesty

All HS codes, duty rates, FTA rates, remedies, and rulings in `04_seed.sql` are
**fabricated and internally consistent for demo purposes** — not real CBP data.
Keep the disclaimers in the README/UI when touching seed data.

## Testing

`backend/tests/` is pure-unit (duty + margin engines, extraction validation), no
DB required. End-to-end verification is manual: run setup, hit `/api/health`
(reports `setup_complete`), `/api/dashboard`, `/api/recommendations`; upload
`data/samples/monitor_invoice.csv`; exercise a decision + re-optimize cycle
(must return 200 and preserve `superseded` rows); and run the workbench loop —
`POST /api/products/1/whatif` (try `{"overrides":{"origin_iso":"VN"}}` — the
301 surcharge must disappear from the baseline), `POST .../finalize`, then
`GET /api/plans/{id}/export` (XLSX must contain six sections).
