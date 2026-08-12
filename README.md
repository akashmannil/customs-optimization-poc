# Customs Optimization Engine — POC

Local-first AI that ingests product/shipment documents, recommends customs
duty-saving levers, and models the **profit-margin impact for both the customer
and the company** — with deterministic dollar figures and a citation + graph
path behind every recommendation.

The centerpiece is the **Optimizer workbench**: after upload you land in an
interactive what-if panel where you adjust constraints (origin country, declared
value, sell price, quantity, freight, department) and a **customer/company
savings split slider**, watch duty / unit price / margin update live in charts
and option rows, then **finalize** the chosen option and **export** it as an
XLSX/JSON audit report.

> Built from `Customs_Optimization_POC_Plan.pdf`. Core principle (unchanged): the
> **LLM reasons and explains, structured data decides, and a deterministic rules
> engine verifies every dollar figure.**

## What this implements

| Plan area | Status here |
| --- | --- |
| Knowledge graph (products, HS codes, countries, FTAs, shipments, rulings) | **Apache AGE** graph, rebuilt from relational data; visible in the UI graph explorer |
| Semantic retrieval | **pgvector** (HNSW, cosine) over HS-code & ruling embeddings |
| Hybrid retrieval | pgvector finds candidates → graph **confirms** a defensible edge/path exists; unconfirmed matches are honestly labeled `SEMANTIC_MATCH` and never auto-approve |
| Ingestion & parsing (Phase 1) | FastAPI upload → PyMuPDF / openpyxl / CSV → regex+LLM field extraction, schema-validated before insert |
| Classification & rules (Phase 3) | LLM proposes levers; deterministic `Decimal` duty engine computes & gates them |
| Realistic duty model | Compound rates (ad-valorem + per-unit specific) **and trade-remedy surcharges** (Section 301-style, matched by origin + HS prefix) — escaping a remedy list via reclassification is itself a computed lever |
| Margin optimization ("for customer and company") | Landed-cost + profit-margin model per product; every option shows the duty saving **split between a customer price reduction and a company margin uplift**, tunable per scenario |
| What-if workbench | Stateless `POST /whatif` recomputes all options under user overrides (origin, values, qty, dept, split) — pure rules-engine math, safe to call per keystroke; sourcing shifts (e.g. CN→VN) instantly re-price remedies and FTA eligibility |
| Finalize & export | `POST /finalize` re-derives figures server-side, locks a `finalized_plans` row, and exports an XLSX/JSON audit report (scenario, duty math, benefit split, citation, graph path) |
| Cost-saving levers (Section 8) | Full lever catalog; HS reclassification + FTA origin computed end-to-end |
| UI & reporting (Phase 4) | React: upload, review queue, cost dashboard, interactive graph explorer |
| Confidence gating / trust boundary | Recommendations below threshold route to a human review queue |
| Auditability | Every recommendation carries a citation + an explicit graph path; re-optimizing **supersedes** old recommendations instead of deleting them, so broker-decision history is never destroyed |
| Fine-tuning loop (Phase 5 prep) | `GET /api/corrections/export` emits broker decisions as JSONL — the labeled set for a future LoRA run |

## Platform adaptation (Mac/MLX → Windows)

The plan targets an Apple M4 Pro with **MLX**, which is Apple-only. This build runs
on Windows and abstracts inference behind a **pluggable provider**:

- **`mock`** (default) — deterministic, dependency-free embeddings + templated
  explanations. The entire pipeline runs **offline with zero model setup**.
- **`ollama`** — local cross-platform inference (the MLX stand-in; an RTX 2060
  handles a 7B model). `ollama pull qwen2.5:7b-instruct` (+ `nomic-embed-text`).
- **`anthropic`** — Claude API for quality benchmarking (not local; sends text off-box).

Postgres + **pgvector + Apache AGE** run in Docker (AGE has poor native Windows
support); the app runs natively for fast iteration.

## Architecture

```text
React SPA  ──HTTP──►  FastAPI  ──►  Pipeline: parse → extract(LLM) → retrieve
(upload, review,                      (pgvector + graph) → reason(LLM)
 dashboard, graph)                    → VALIDATE (deterministic rules engine)
                                      → cost report → log correction
                                          │
                            Postgres 16 + pgvector + Apache AGE (Docker)
```

## Prerequisites

- Docker Desktop (running)
- Python 3.12
- Node 18+

## Quick start

```powershell
# 0. from the repo root
copy .env.example .env

# 1. Database (builds pgvector + AGE from source the first time — a few minutes)
docker compose up -d --build

# 2. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m app.scripts.setup      # embeds data, builds graph, pre-optimizes
.\.venv\Scripts\python run.py                     # serves on http://localhost:8000

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev                                       # http://localhost:5173
```

Open <http://localhost:5173>. The header shows the active providers and graph
size. `GET /api/health` reports setup status.

> Start the backend with `python run.py`, **not** `python -m uvicorn` — on
> Windows, psycopg's async driver needs the SelectorEventLoop that `run.py`
> creates before uvicorn starts. Re-running `python -m app.scripts.setup` is
> idempotent. Changing anything under `db/init/` requires
> `docker compose down -v && docker compose up -d --build` (the init SQL is
> baked into the image) and a fresh setup run. The DB listens on host port
> **15432** — if it ever fails to bind, check Windows' excluded port ranges
> (`netsh interface ipv4 show excludedportrange protocol=tcp`).

## Switching to local LLM inference (Ollama)

```powershell
ollama serve
ollama pull qwen2.5:7b-instruct
ollama pull nomic-embed-text
```

Then in `.env`:

```ini
LLM_PROVIDER=ollama
EMBED_PROVIDER=ollama
EMBED_DIM=384        # nomic is 768; the adapter truncates to 384. For full
                     # fidelity set 384 -> 768 in db/init/02_schema.sql + recreate volume.
```

Restart the backend and re-run `python -m app.scripts.setup`.

## Trying it

- **Upload** — drop `data/samples/monitor_invoice.csv` (or a PDF/XLSX, ≤20 MB).
  It parses → extracts → optimizes, then drops you straight into the Optimizer.
- **Optimizer (the workbench)** — adjust origin, declared value, sell price,
  quantity, freight, department, the customer/company split slider, and which
  levers are allowed. Charts (margin by option, customer unit price) and option
  rows update live. Try switching the monitor's origin CN → VN and watch the
  Sec-301-style surcharge vanish from the baseline. Select a row → **Finalize**
  → download the XLSX/JSON report.
- **Cost Dashboard** — portfolio duty (incl. surcharges), revenue, current
  margin, and the margin ceiling if every best saving were captured.
- **Review Queue** — low-confidence items await approval; approve/reject is
  logged to `corrections`. Re-optimizing never erases decided items — they
  become `superseded` history (visible via the queue filter).
- **Finalized** — every locked-in plan with its split, margin outcome, and
  export links.
- **Knowledge Graph** — the domain graph; hover an edge for its relationship.

The seeded products demonstrate the levers (illustrative rates):

| SKU | Winning lever | Why |
| --- | --- | --- |
| `MON-27-4K` (CN) | HS reclassification | monitor w/o tuner → 8528.52: escapes the 5% base rate **and** the 7.5% Sec-301-style surcharge on 8528.72, backed by ruling NY N301245 |
| `SHOE-LTHR-01` (MX) | FTA origin (USMCA) | Mexican origin qualifies 6403.99 for 0% preferential; a compound-rate semantic candidate (7.5% + $0.90/pair) routes to review |
| `KIT-PLATE-6` (CN) | HS reclassification | plastic tableware → specific heading 3924.10 (3.4% vs 5.3% base); the chapter-39 25% surcharge applies either way and is shown in both totals |

## API surface

| Endpoint | Purpose |
| --- | --- |
| `POST /api/upload` | Ingest a document (20 MB cap) and optimize the extracted product |
| `POST /api/products/{id}/whatif` | **Workbench**: recompute all options under constraint overrides + savings split — stateless, deterministic, no LLM |
| `POST /api/products/{id}/finalize` | Lock in an option: persist scenario, write `finalized_plans`, refresh recommendations (figures re-derived server-side) |
| `GET /api/plans`, `GET /api/plans/{id}/export[.json]` | Finalized plans + XLSX/JSON audit report |
| `GET/POST /api/products`, `POST /api/products/{id}/optimize` | Product CRUD + re-optimization (supersedes prior recommendations) |
| `GET /api/recommendations?status=…` | Review queue (superseded excluded unless requested) |
| `POST /api/recommendations/{id}/decision` | Broker approve / reject / modify → `corrections` |
| `GET /api/corrections/export` | Broker decisions as JSONL (future fine-tuning set) |
| `GET /api/dashboard`, `GET /api/reports/product/{id}` | Margin-aware rollups and per-product report |
| `GET /api/graph`, `GET /api/countries`, `GET /api/departments` | Graph snapshot + reference data |
| `GET /api/health` | DB / setup / provider status |

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest -q   # duty + margin math, savings split, gating, extraction validation
```

## Project layout

```text
db/            Dockerfile (PG16 + pgvector + AGE) + init SQL (schema, graph, seed)
backend/app/
  llm/         pluggable providers: mock | ollama | anthropic (+ prompts)
  pipeline/    parse, extract (schema-validated), retrieve (incl. remedies),
               orchestrator, whatif (workbench compute + finalize)
  rules/       deterministic duty + margin math, lever catalog, confidence gating
  api/         FastAPI routers (upload, products, workbench, plans, recommendations,
               corrections, graph, reports, reference)
  graph.py     Apache AGE / openCypher helpers (random dollar-tag quoting)
  scripts/     setup.py — embeddings + graph ETL (idempotent)
frontend/src/  React app (dashboard, upload, optimizer workbench, review queue,
               products, finalized plans, graph)
CLAUDE.md      conventions, invariants, and gotchas for AI-assisted development
```

## Security posture (POC)

- Cypher queries are wrapped in **random** dollar-quote tags so user-supplied
  document text can't break out of AGE's string quoting; all interpolated values
  are escaped.
- Uploads are capped at 20 MB and parsed with non-executing libraries.
- LLM extraction output is schema-validated before touching the database; LLM
  text never becomes a number.
- There is **no authentication** — this is a localhost, single-user POC. Add
  auth/roles before any shared deployment.

## Deliberate deferrals (future options)

- **Real data ETL** — USITC HTS schedule + CBP CROSS rulings to replace the
  fabricated seed.
- **Shipment-level levers** — de minimis, consolidation/splitting, FTZ deferral
  over the existing `shipments` tables.
- **Effective-dated rates** and MPF/HMF-style fees in the duty engine.
- **Async ingestion** (background tasks + progress over WebSocket) to lift the
  in-request pipeline and upload cap.
- **Evaluation harness** for the plan's §2.2 targets (extraction accuracy,
  broker acceptance rate); confidence-weight calibration from `corrections`.
- **OCR fallback** (Tesseract/PaddleOCR) for scanned PDFs — stub marked in
  `pipeline/parse.py`.
- **Auth + roles**, report export (XLSX/PDF), full Docker Compose packaging,
  Tauri desktop wrapper.

## Important caveats

- HS codes, duty rates, FTA rates, trade remedies, and rulings in the seed are
  **illustrative and fabricated** for demonstration — not real CBP data. Do not
  file against them.
- This is a technical POC blueprint, not legal/trade-compliance advice;
  classifications and duty strategies must be reviewed by a licensed customs
  broker.
