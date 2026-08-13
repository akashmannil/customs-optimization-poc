# Customs Optimization Engine — POC

Local-first AI for a Canadian customs brokerage. It ingests product/shipment
documents, costs duty-saving levers against the CBSA Customs Tariff (and the
HTSUS for the US leg), and models the profit impact for customer and company.

**Core invariant: the LLM reads and explains, structured data decides, and the
deterministic rules engine computes every dollar figure.** No LLM output may
become a duty amount, saving, margin, tax, or confidence score. The rule-update
layer extends this rather than weakening it: a model may propose *structured
rule data*, which is validated, grounded against its own quoted source, and
approved by a human before it can affect any figure.

## Commands

All commands assume the repo root (`d:\portfolio\poc`) unless noted.

```powershell
docker compose up -d --build                  # DB (Postgres16 + pgvector + Apache AGE)
cd backend
.\.venv\Scripts\python -m app.scripts.setup   # idempotent: embeds, rebuilds graph, optimizes
.\.venv\Scripts\python -m app.scripts.setup --as-of 2025-06-01   # cost against an older edition
.\.venv\Scripts\python run.py                 # backend on :8000  (NOT `-m uvicorn` — see Gotchas)
.\.venv\Scripts\python -m pytest -q           # unit tests (no DB needed)
cd ..\frontend
npm run dev                                   # frontend on :5173 (proxies /api -> :8000)
npm run build                                 # tsc --noEmit + vite build (use as typecheck)
```

Schema lives in `db/init/*.sql` and is **baked into the Docker image** — after
editing any init SQL you must `docker compose down -v && docker compose up -d
--build` (destroys data), then re-run `app.scripts.setup`.

To restart the backend on Windows, kill the old process first — a second
`run.py` silently fails to bind and the stale one keeps serving old code:

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*run.py*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```

## Architecture

```text
frontend/src/
  costing.tsx            jurisdiction + as-of date, app-wide (NOT in App.tsx — cycle)
  theme.tsx              light | dark | system; applied before paint
  components/            Dashboard, Upload, Workbench, ReviewQueue, Products,
                         Plans, GraphExplorer, RulesConsole, Provenance
backend/app/
  config.py              pydantic-settings; reads .env at repo root
  db.py                  async psycopg pool; pgvector + AGE per connection; checked on lease
  graph.py               Apache AGE openCypher helpers (see Gotchas)
  llm/                   pluggable providers: mock (default) | ollama | anthropic
    prompts.py           the model-reasoning integration points
    mock.py              deterministic embedder + explainer + instrument parser
  pipeline/
    parse.py             PDF/XLSX/CSV -> text (OCR is a marked stub)
    extract.py           line-anchored regex baseline + LLM overlay -> validated_fields()
    retrieve.py          every lookup scoped by (jurisdiction, as_of)
    orchestrator.py      candidate gathering + optimize_product; load_scenario()
    whatif.py            stateless what_if(); finalize(); portfolio_options(); batch_impact()
  rules/                 THE TRUST BOUNDARY — deterministic, Decimal-only
    duty.py              assess_duty(): schedule rate + stacked measures; deferral_benefit()
    tax.py               GST/HST/PST/QST + US MPF/HMF; recoverable split out
    margin.py            landed cost, margin, customer/company split, tax float
    engine.py            evaluate(): duty math + structural confidence + gating + provenance
    levers.py            closed, jurisdiction-scoped lever catalog
  rules_admin/           THE RULE-UPDATE BOUNDARY — model proposes, humans decide
    schemas.py           payload validation, % -> fraction, grounding, scoring
    registry.py          versions, review, activation, rollback, diff_between()
    ingest.py            paste / file / opt-in URL fetch -> proposals
    guidance.py          runtime prompt steering, DB-stored
  api/                   upload, products, workbench, plans(+XLSX), recommend(+corrections),
                         graph_api(+options/impact), reports, reference, rules, guidance
  scripts/setup.py       idempotent ETL: embeddings, graph rebuild, pre-optimization
db/init/                 01 extensions, 02 schema, 03 graph,
                         04 reference (countries/jurisdictions/treatments/rule versions),
                         05 CA seed, 06 US seed, 07 operational seed
```

Retrieval is hybrid: **pgvector proposes, the graph confirms.** A
reclassification is only `graph_confirmed` if an `ALT_CLASSIFICATION` edge
exists; semantic-only matches are labeled `SEMANTIC_MATCH` and score below the
auto-approve threshold. A treatment claim is confirmed when an agreement both
covers the item and includes the origin country.

## Domain rules that must hold

### Scoping — every lookup takes both

- **Jurisdiction.** A tariff item only means something inside an importing
  country's schedule. `hs_codes`, `tariff_rates`, `trade_measures`,
  `tariff_treatments` and `customs_rulings` are all keyed by `jurisdiction_iso`;
  8528.52 in the CA schedule is a different row from 8528.52 in the US one, and a
  graph edge must never cross between them.
- **As-of date.** Every rate-bearing row carries `[effective_from,
  effective_to)`. `retrieve.IN_FORCE` is the shared predicate. Re-costing a
  two-year-old entry is a parameter, not a different code path.

### Money

- **Decimal, never float.** All duty arithmetic goes through `rules/duty.py`
  (`ROUND_HALF_UP` at cents). Don't re-derive duty in SQL or TS. SQL may *fetch*
  rate/measure/tax rows; the arithmetic then runs through `rules/` — that is how
  `reports._portfolio_totals` works, and it is the only sanctioned shape.
- **Totals are per currency.** CAD and USD are never summed. `/api/dashboard`
  returns a block per currency; `batch_impact` reports `mixed_currency` instead
  of adding.

### Duty composition

- `total_duty = schedule_duty + measures_duty` where
  `schedule_duty = value*qty*ad_valorem + qty*specific` for the **claimed
  treatment column**, and each measure (surtax / SIMA AD / SIMA CVD / s.301 /
  safeguard) is costed and reported individually.
- **A preferential treatment replaces the base rate but does not remove a
  measure** whose instrument says it survives (`survives_preference`). This is
  why `_treatment_candidates` keeps surviving measures on *both* sides.
- **Reclassifying outside a measure's HS prefix escapes it entirely** — usually
  worth far more than the base-rate difference. `_measure_note` says so in prose;
  `build_provenance` marks the removed measure.
- **Deferral is not saving.** A bonded warehouse or FTZ postpones duty. The
  benefit is `duty.deferral_benefit()` — carrying cost at `COST_OF_CAPITAL` — not
  the duty itself.

### Tax

- GST/HST is assessed on the **duty-paid value** (value for duty + duty +
  measures). In an HST province the harmonized rate **replaces** the federal GST
  rather than stacking (`tax.select_applicable`).
- **Recoverable tax is not landed cost.** A registrant reclaims GST/HST as an
  input tax credit, so putting it in landed cost overstates COGS and understates
  margin. It is reported separately as `tax_float`. Provincial tax collected at
  the border is not recoverable and *is* in landed cost.
- US MPF respects its per-entry floor and cap.

### Margin

`landed = (declared + freight)·qty + duty + non_recoverable_tax`;
`margin = sell_price·qty − landed`. A saving S splits via `customer_share` c into
a customer price cut (S·c) and company margin uplift (S·(1−c)); the two parts
must sum exactly to S. `sell_price` may be NULL — margin fields go None, duty
math still stands.

### Levers

- The catalog is **closed and jurisdiction-scoped** (`rules/levers.py`).
  First-sale valuation is US-only (Canada values on the last sale to a purchaser
  in Canada); Duties Relief is CA-only. Offering a lever where it does not exist
  is worse than not offering it.
- `always_review` levers (relief, drawback, deferral, remission, SIMA normal
  value) **never auto-approve** regardless of confidence. Their arithmetic is
  exact; their eligibility is discretionary. Confidence measures evidence, the
  gate measures authority — don't conflate them by lowering the score instead.
- Programme levers stay silent until the scenario asserts the facts they need
  (`reexport_share`, `deferral_days`), so they never manufacture a saving.

### Workbench

- **`what_if()` is stateless and LLM-free** — pure recomputation, safe per
  keystroke. LLM rationales are generated only by `optimize_product` / `finalize`.
- **`finalize()` re-derives everything server-side.** Client-sent numbers are
  never trusted. It persists overrides *and* the new classification/treatment
  (those change what the good is going forward), re-links graph edges, writes a
  `finalized_plans` row, and refreshes recommendations.
- `coverage.unpriced_items` reports options hidden because no rate exists on the
  chosen date. A historical view must not quietly lose options.

### Rule updates

- The model may only ever write `rule_changes`. Reaching a rate table requires
  schema validation, reference checks, grounding, human approval, and activation.
- **Activation never updates in place.** It closes the row it replaces
  (`effective_to = new.effective_from`), records what it closed, then inserts
  stamped with the version id. That is what makes past figures reproducible and
  rollback possible. Activation is all-or-nothing.
- **Grounding**: the figure must appear in the source sentence the model quoted.
  A proposal with no numeric fields reports `grounded: None`, not `False`.
- Percentages become fractions once, in `schemas._as_fraction`. A bare number > 1
  is a percentage.
- Model guidance never reaches the rules engine — it can produce a poor
  explanation, never a wrong number.

### Other invariants

- **Never DELETE recommendations** — mark them `superseded` (`corrections`
  FK-references them, and decision history is the future fine-tuning set). All
  list queries exclude `superseded` by default.
- **LLM extraction output must pass `extract.validated_fields()`** before any DB
  insert; provider `explain()` text must contain no dollar figures.
- Confidence comes only from structural signals in `engine.confidence_score` —
  reproducible regardless of provider.
- Ingestion decisions made on the operator's behalf (rejected tariff item,
  assumed destination, inferred classification) are returned as `notes` and
  shown in the UI. A silent assumption is how a wrong classification reaches a
  filing.

## Gotchas (hard-won, do not rediscover)

- **Windows + psycopg async**: requires `SelectorEventLoop`. `run.py` creates it
  explicitly and runs uvicorn's `Server.serve()` on it. `python -m uvicorn` and
  `--reload` will fail with `PoolTimeout` — don't "fix" the README back to them.
- **A second `run.py` silently fails to bind** and the stale process keeps
  serving old code, which looks exactly like "my change did nothing". Kill by
  command line before restarting (see Commands).
- **The pool uses `dict_row`** (`db.py`): every `fetchone()/fetchall()` returns
  dicts. Index rows by column name, never by position.
- **Apache AGE quoting**: cypher must be a dollar-quoted SQL constant. AGE can't
  bind parameters normally, so values are inlined via `graph.cy_lit` and the
  whole query is wrapped in a **random** dollar tag (`run_cypher`) — a fixed tag
  would be injectable from uploaded document text. Keep both properties.
- **AGE result parsing**: returned agtype has `::vertex`/`::edge` suffixes;
  `graph.parse_agtype` strips them. `LOAD 'age'` + `ag_catalog` on the search
  path happen per-connection in `db._configure`.
- **`jsonb || json` is not an operator.** Concatenating a `Json()` parameter onto
  a jsonb column needs `%s::jsonb`.
- **Never `SELECT *` from `products` in API responses** — it ships the 384-dim
  embedding vector. Use the explicit column list in `api/products.py`.
- **psycopg `%` escaping**: literal `%` in SQL (e.g. `LIKE x || '%%'`) must be
  doubled whenever parameters are passed.
- **Extraction patterns must be anchored to one line.** Documents parse to
  label/value lines (CSV and XLSX become tab-separated), so a pattern that can
  cross a newline will pair a label with the *next* row's number — a "Field,Value"
  header once turned a $245.00 declared value into 32, silently. Use `_SEP`/`_GAP`
  from `extract.py`, never bare `\D` or `\s`.
- **`Intl.NumberFormat` with `currencyDisplay: "narrowSymbol"` renders CAD and
  USD identically as `$` in en-CA.** The default display is deliberate.
- `EMBED_DIM` (env) must match the `VECTOR(384)` columns in `02_schema.sql`;
  changing providers to a different native dim means changing both + DB rebuild.
- **DB host port is 15432** (not 5432/5433): Windows/Hyper-V reserves excluded
  port ranges that often cover ~5400–6500 after a reboot. If the DB won't start,
  check `netsh interface ipv4 show excludedportrange protocol=tcp` first.

## Providers

`LLM_PROVIDER` / `EMBED_PROVIDER` select the implementation
(`backend/app/llm/__init__.py`). `mock` is deterministic and fully offline — the
default for dev/demo, and it includes a real sentence-level customs-instrument
parser so the rule-update flow works with no model installed. `ollama` is the
local-inference path (cross-platform stand-in for the plan's MLX). `anthropic`
uses the Claude API for benchmarking only — it is *not* local-first, and the
header chip says so. New providers implement the three protocols in `llm/base.py`
(`extract`, `explain`, `propose_rules`) — note none of them returns a number.

## Frontend notes

- **Costing basis lives in `costing.tsx`, not `App.tsx`.** Every view consumes
  it; having views import from the component that renders them is a module cycle
  that only works by accident of evaluation order.
- Theme has **three** states. `system` is the default and writes no `data-theme`,
  so `prefers-color-scheme` applies; `light`/`dark` are explicit overrides. Every
  colour is a token redefined per theme.
- Motion collapses under `prefers-reduced-motion`. Keep it that way.
- `Cited` (components/Provenance.tsx) wraps figures with their sources. New
  figures that come from the rules engine should carry provenance.

## Testing

`backend/tests/` is pure-unit (duty, tax, margin, engine gating, extraction
validation, rule-proposal validation, instrument parsing), no DB required.

End-to-end verification is manual — see the numbered list in the README.

## Documentation site

`docs/` is a static, dependency-free docs site (open `docs/index.html` directly;
no server needed). 14 pages: domain primer, architecture, data model, rules
engine, pipeline, graph, rule updates, API reference, frontend, testing,
gotchas, glossary. `docs/assets/docs.js` renders the shared nav, TOC, search and
syntax highlighting from one `NAV` definition — add a page there when you add
one to disk.

**Keep it true.** Line counts, endpoint counts, table counts and the worked
example were read from the running system, not written from memory. If you
change a quoted snippet in the code, the doc that quotes it is stale.

## Data honesty

All tariff items, rates, treatments, surtax orders, SIMA findings, taxes and
rulings in `db/init/0[4-7]_*.sql` are **fabricated and internally consistent for
demo purposes** — not real CBSA or CBP data. The *structure* mirrors the real
systems; the numbers do not. Keep the disclaimers in the README and the UI footer
when touching seed data.
