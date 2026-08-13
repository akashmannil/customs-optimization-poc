# Customs Optimization Engine — POC

Local-first AI for a Canadian customs brokerage. It ingests product and shipment
documents, costs every duty-saving lever against the **CBSA Customs Tariff** (and
the **HTSUS** for the US leg of the book), and models the profit impact for both
the customer and the company — with a deterministic dollar figure, a citation, a
rule version and a graph path behind every recommendation.

> **Core invariant:** the LLM reads and explains, structured data decides, and a
> deterministic rules engine computes every dollar figure. No model output ever
> becomes a duty amount, a saving, a margin, or a confidence score.

Three things make it more than a classifier:

1. **Duty is not the whole cost.** A line is assessed as a tariff-schedule rate
   on a claimed treatment column, *plus* the surtax orders and SIMA anti-dumping
   / countervailing duties that stack on top and survive a preference claim, plus
   GST/HST and provincial tax with recoverable and non-recoverable separated.
   Escaping a surtax by reclassifying is routinely worth ten times the base-rate
   difference — and the engine shows exactly that.

2. **Rules are dated, and so are the answers.** Every rate row carries
   `[effective_from, effective_to)` and a rule version. Nothing is updated in
   place, so any past duty figure stays reproducible, and "cost this as of
   2025-06-01" is a parameter rather than a different system.

3. **The model can update the rules — but only propose.** Feed it a customs
   notice; it returns structured, dated, *quoted* proposals. Each is
   schema-validated, checked against the sentence it claims to have read it from,
   scored on structural evidence, and reviewed by a person before activation.

📖 **Full documentation:** open [`docs/index.html`](docs/index.html) in a browser. It needs no
server — a beginner-friendly walkthrough of the domain, the architecture and every module, with
code snippets and the reasoning behind each decision.

---

## Quick start

```powershell
docker compose up -d --build                    # Postgres 16 + pgvector + Apache AGE
cd backend
.\.venv\Scripts\python -m app.scripts.setup     # idempotent: embed, build graph, optimize
.\.venv\Scripts\python run.py                   # backend on :8000  (NOT `-m uvicorn` — see Gotchas)
cd ..\frontend
npm install && npm run dev                      # frontend on :5173
```

Then open <http://localhost:5173>. `LLM_PROVIDER=mock` is the default, so the
whole thing — including rule ingestion — runs offline with no model to install.

Try, in order:

| Do this | See |
| --- | --- |
| Open **Cost dashboard** | Duty, margin and recoverable tax float, reported per currency |
| Change **as of** in the header to `2025-06-01` | Every figure re-costs against the 2025 tariff edition |
| Upload `data/samples/monitor_invoice.csv` | 12,250 CAD found by moving out of the surtaxed 8528.72 line — and a note saying what ingestion assumed |
| Open **Knowledge graph**, click the `8528.52.00.00` node | Every line that can move there is applied and the whole book is re-costed |
| **Rules → Ingest**, paste `data/samples/cbsa_customs_notice_illustrative.txt` | 8 dated proposals, 7 grounded in the source text; approve, activate, then re-cost as of 2027 |

---

## What it implements

### Customs model

| Concept | How it is modeled |
| --- | --- |
| **Jurisdiction** | `CA` (CBSA Customs Tariff, CAD) and `US` (HTSUS, USD) coexist. Tariff items, rates, measures and rulings are all keyed by jurisdiction, so the same eight digits carry different rates in each |
| **Tariff treatments** | The CBSA column model — MFN, GPT, LDCT, UST, MXT, CEUT, UKT, CPTPT, KRT, CIAT, GT — with the numeric treatment code that appears on the accounting line. The US schedule fits the same shape (Column 1 General / Special / Column 2), which is what lets one engine serve both |
| **Treatment eligibility** | Date-versioned per origin country, because beneficiary lists change by order in council. China's closed GPT period is seeded, so a 2014 costing and a 2026 costing legitimately disagree |
| **Surtax orders** | Stack on the schedule rate, matched by origin + HS prefix, and **survive a preference claim**. Flagged where a remission framework exists |
| **SIMA** | Anti-dumping and countervailing duties as separate measures with their own CITT/CBSA case references |
| **Section 301** | The same measure model, on the US side |
| **GST / HST / PST / QST** | Assessed on the duty-paid value. An HST province's rate *replaces* the federal GST rather than stacking. Recoverable tax is kept out of landed cost and reported as a working-capital float |
| **US user fees** | MPF with its per-entry floor and cap, and HMF |
| **Relief programmes** | Duties Relief (s.89), drawback, customs bonded warehouse, FTZ, first-sale — each scoped to where it legally exists |
| **Compound rates** | Ad valorem + per-unit specific, both sides of every comparison |

### Levers

Closed, named and auditable. `auto` levers are computed end to end:

- **Reclassification** — move to a correct, lower-duty item, which may also take
  the goods outside a surtax or SIMA finding that names the current one.
- **Tariff treatment claim** — claim a column the origin already qualifies for.
  The saving reflects only the base rate, because measures survive.
- **Surtax remission**, **Duties Relief**, **drawback**, **bonded/FTZ deferral** —
  computed, but always routed to a broker: the arithmetic is exact, the
  eligibility is discretionary. Deferral is valued as the *financing cost* of the
  deferred money, not as duty saved, because a bonded warehouse postpones duty
  rather than removing it.

Levers are jurisdiction-scoped. First-sale valuation is US-only — Canada values
on the last sale to a purchaser in Canada — and the Duties Relief Programme is
Canadian. Offering a lever where it does not legally exist would be worse than
not offering it.

### The rule-update layer

```text
  paste / upload / (opt-in) URL fetch
                │
                ▼
      local model proposes  ──►  rule_changes (status: proposed)
                │                     │
                │                     ├── schema validated (a rate is a number in [0,1])
                │                     ├── references checked (the item/treatment/country exists)
                │                     ├── GROUNDED against the sentence it quoted
                │                     └── scored on structural evidence only
                ▼
        human approves  ──►  activate  ──►  rate tables
                                              │
                                   closes the row it replaces
                                   (never overwrites) ──► rollback possible
```

The grounding check is the one that matters: a proposal must quote its source
sentence, and the figure must actually appear in that sentence. A model that
invents a rate scores below the line and lands in front of a reviewer instead of
in a rate table. Percentages are converted to fractions once, at this boundary,
which is what stops a 25% surtax being stored as 2500%.

**Model guidance** lets the customs team write house rules and worked examples
that are injected into prompts at request time — no deploy, no retraining.
`/api/guidance/preview` shows the assembled fragment verbatim, because steering
you cannot read is steering you cannot debug. Guidance shapes how documents are
read and how justifications are worded; it never reaches the rules engine, so it
can produce a poor explanation but never a wrong number.

**Network policy.** Fetching a rule source over the internet is the only outbound
call the system can make. It is off unless `ALLOW_REMOTE_RULE_FETCH=true` *and*
the host is on `REMOTE_RULE_FETCH_ALLOWLIST`. Local-first is the default, not a
mode — which is the point of running the model locally in the first place.

### Retrieval

Hybrid by design: **pgvector proposes, the graph confirms.** A reclassification
is only `graph_confirmed` when an `ALT_CLASSIFICATION` edge exists; semantic-only
matches are labeled `SEMANTIC_MATCH` and score below the auto-approve threshold.
A treatment claim is confirmed when an agreement both covers the item and
includes the origin country.

### Interactive knowledge graph

The graph is the control surface, not a picture. Node size is the saving on
offer; a green dot means options are attached. Clicking a tariff-item or
treatment node applies every option that moves goods onto it and re-costs the
whole book through the same rules engine that costs a single line — so "what if
we moved everything that could go to 8528.52?" is one click and a real figure
with real provenance. One option per product is honoured, because a line can only
take one lever.

### Provenance

Every figure can name its sources. Hovering a duty or a saving shows the rate
rows, the surtax and SIMA measures (struck through when the option removes them),
the supporting ruling, and the rule version and effective date behind each. The
same list is written into `finalized_plans` and printed in the XLSX export.

---

## Architecture

```text
React SPA  ──HTTP──►  FastAPI  ──►  Pipeline: parse → extract(LLM) → retrieve
                                     (pgvector + graph, scoped by jurisdiction
                                      and as-of date) → reason(LLM)
                                     → COST (deterministic rules engine)
                                     → report → log correction
                                         │
                           Postgres 16 + pgvector + Apache AGE (Docker)
```

```text
frontend/src/
  costing.tsx            jurisdiction + as-of date, app-wide
  theme.tsx              light / dark / system, persisted, applied before paint
  components/
    Dashboard            per-currency duty, margin, tax float
    Upload               ingest + what ingestion assumed
    Workbench            live what-if: duty split by measure, tax, landed, margin
    ReviewQueue          the trust boundary
    Products, Plans
    GraphExplorer        interactive graph + batch impact
    RulesConsole         timeline, diff, ingest, review, guidance
    Provenance           source attribution on the figures themselves

backend/app/
  config.py              pydantic-settings; reads .env at repo root
  db.py                  async psycopg pool; pgvector + AGE configured per connection
  graph.py               Apache AGE openCypher helpers (see Gotchas)
  llm/                   pluggable: mock (default) | ollama | anthropic
    prompts.py           the model-reasoning integration points
    mock.py              deterministic embedder, explainer, and instrument parser
  pipeline/
    parse.py             PDF/XLSX/CSV → text (OCR is a marked stub)
    extract.py           line-anchored regex baseline + LLM overlay → validated_fields()
    retrieve.py          every lookup scoped by jurisdiction and as-of date
    orchestrator.py      candidate gathering: reclassification, treatment, programmes
    whatif.py            stateless what_if(), finalize(), portfolio_options(), batch_impact()
  rules/                 THE TRUST BOUNDARY — deterministic, Decimal-only
    duty.py              schedule rate + stacked measures; deferral financing value
    tax.py               GST/HST/PST/QST, US MPF/HMF; recoverable split out
    margin.py            landed cost, margin, customer/company split, tax float
    engine.py            evaluate(): duty math + structural confidence + gating + provenance
    levers.py            closed, jurisdiction-scoped lever catalog
  rules_admin/           THE OTHER TRUST BOUNDARY — model proposes, humans decide
    schemas.py           payload validation, unit conversion, grounding, scoring
    registry.py          versions, review, activation, rollback, diff
    ingest.py            paste / file / opt-in URL → proposals
    guidance.py          runtime prompt steering
  api/                   routers: upload, products, workbench, plans(+XLSX), recommend,
                         graph_api(+options/impact), reports, reference, rules, guidance
  scripts/setup.py       idempotent ETL: embeddings, graph rebuild, pre-optimization

db/init/                 01 extensions, 02 schema, 04 reference, 05 CA, 06 US, 07 ops
```

## Platform adaptation (Mac/MLX → Windows)

The original plan targets Apple MLX. This build abstracts inference behind a
pluggable provider:

- **`mock`** (default) — deterministic embeddings, templated explanations, and a
  real sentence-level parser for customs instruments. The entire pipeline,
  including rule ingestion, runs **offline with zero model setup**.
- **`ollama`** — local cross-platform inference, the MLX stand-in. An RTX 2060
  handles a 7B model at 4-bit. `ollama pull qwen2.5:7b-instruct` (+
  `nomic-embed-text`).
- **`anthropic`** — Claude API, for benchmarking the local path. **Not
  local-first**: it sends document and rule text off the machine. The header chip
  says so when it is active.

Postgres + pgvector + Apache AGE run in Docker (AGE has poor native Windows
support); the app runs natively for fast iteration.

## Configuration

See `.env.example`. The settings worth knowing:

| Variable | Default | Why it matters |
| --- | --- | --- |
| `LLM_PROVIDER` | `mock` | `mock`/`ollama` keep everything on the machine |
| `DEFAULT_JURISDICTION` | `CA` | Which tariff applies when a document doesn't say — decides every rate downstream |
| `DEFAULT_PROVINCE` | `ON` | Which GST/HST rows apply |
| `CONFIDENCE_THRESHOLD` | `0.70` | Below this, a recommendation routes to a broker |
| `COST_OF_CAPITAL` | `0.08` | Values duty *deferral*, which is financing, not saving |
| `ALLOW_REMOTE_RULE_FETCH` | `false` | The only outbound network call, off by default |
| `REMOTE_RULE_FETCH_ALLOWLIST` | CBSA/USITC hosts | Where a fetch may go if enabled |

## Testing

```powershell
cd backend
.\.venv\Scripts\python -m pytest -q      # 72 unit tests, no DB required
cd ..\frontend
npm run build                            # tsc --noEmit + vite build
```

Unit tests cover the two trust boundaries: duty and tax arithmetic, lever gating
and confidence, and the rule-proposal validator (unit conversion, grounding,
scoring) plus the offline instrument parser.

End-to-end verification is manual — run setup, then:

1. `GET /api/health` reports `setup_complete` and `local_first`.
2. `GET /api/dashboard` returns per-currency blocks for CAD and USD.
3. Upload `data/samples/monitor_invoice.csv`; expect 12,250 CAD and a clean
   description (no `Description<TAB>` prefix, value 245 not 32).
4. `POST /api/products/5/whatif` with `{"overrides":{"reexport_share":0.4,
   "deferral_days":90}}` — expect the SIMA escape plus relief, drawback,
   remission and deferral, all `needs_review`.
5. `POST /api/products/1/whatif` with `{"overrides":{"origin_iso":"VN"}}` — the
   surtax must disappear from the baseline.
6. Compare `as_of=2025-06-01` and `2027-06-01` on product 3 — 7.5% → 6.5% → 4.5%.
7. `POST /api/rules/ingest` with the sample notice, approve, activate, roll back,
   re-activate; `tariff_rates` must keep one row per period, never overwrite.
8. Decide a recommendation, re-optimize: 200, and `superseded` rows survive with
   their `corrections` FK intact.
9. `GET /api/plans/{id}/export` — XLSX with eight sections.

## Data honesty

**Every tariff item, rate, tariff treatment, surtax order, SIMA finding, tax rate
and ruling in this system is fabricated.** They are internally consistent so the
duty math can be exercised end to end, and the *structure* mirrors the real
systems — CBSA treatment codes, CUSMA/CPTPP/CETA membership, surtax orders that
survive a preference claim, GST on the duty-paid value — but none of it is real
CBSA or CBP data. Nothing here is filing-grade. Keep the disclaimers in the UI and
this README when touching seed data.

Real sources, for when this stops being a POC:

- [CBSA Customs Tariff 2026](https://www.cbsa-asfc.gc.ca/trade-commerce/tariff-tarif/2026/menu-eng.html)
- [CBSA D-Memoranda](https://www.cbsa-asfc.gc.ca/publications/dm-md/menu-eng.html)
- [Canadian International Trade Tribunal](https://www.citt-tcce.gc.ca/)
- [HTSUS](https://hts.usitc.gov/)

## Gotchas

- **Windows + psycopg async** requires `SelectorEventLoop`. `run.py` creates one
  explicitly. `python -m uvicorn` and `--reload` fail with `PoolTimeout`.
- **DB host port is 15432.** Windows/Hyper-V reserves excluded port ranges that
  often cover ~5400–6500 after a reboot. Check
  `netsh interface ipv4 show excludedportrange protocol=tcp` before debugging
  anything else.
- **Schema is baked into the Docker image.** After editing `db/init/*.sql`:
  `docker compose down -v && docker compose up -d --build` (destroys data), then
  re-run `app.scripts.setup`.
- **Apache AGE** needs cypher as a dollar-quoted SQL constant and can't bind
  parameters; values are inlined through `graph.cy_lit` inside a **random** dollar
  tag, because a fixed tag would be injectable from uploaded document text.
- **Never `SELECT *` from `products`** in an API response — it ships the 384-dim
  embedding.
