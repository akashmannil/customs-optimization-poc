-- Relational schema. The graph (03) mirrors a subset of these rows as nodes and
-- edges; the relational tables remain the system of record.
--
-- Two structural ideas drive this schema:
--
--   1. **Jurisdiction scoping.** A tariff item only means something inside an
--      importing country's schedule, so HS codes, rates, measures and rulings are
--      all keyed by `jurisdiction_iso` (CA = CBSA Customs Tariff, US = HTSUS).
--      The same eight digits can carry different rates in each.
--
--   2. **Date-versioned rules.** Every rate-bearing row carries
--      [effective_from, effective_to) and a `rule_version_id`. Nothing is ever
--      updated in place: a rule change closes the old row and opens a new one.
--      Every duty figure is therefore reproducible "as of" any date, and every
--      figure can name the rule version that produced it.
--
-- Rates are stored as fractions (0.085 == 8.5%).
--
-- Embedding columns are vector(384) to match the default `mock` embedding
-- provider. If you switch EMBED_PROVIDER to a model with a different native
-- dimension, change the dim here and re-create the volume (or have the provider
-- conform to 384 — see backend/app/llm/).

-- ---------------------------------------------------------------------------
-- Rule registry — the version/date control layer
-- ---------------------------------------------------------------------------
-- A rule version is a named, dated bundle of reference-data changes. It starts
-- as `draft`, is reviewed, and on activation its approved changes are written
-- into the rate tables with this version's id stamped on every row.
CREATE TABLE rule_versions (
    id               SERIAL PRIMARY KEY,
    label            TEXT NOT NULL UNIQUE,   -- 'CBSA-2026-01-01'
    jurisdiction_iso TEXT,                   -- NULL = cross-jurisdiction
    title            TEXT NOT NULL,
    source_kind      TEXT NOT NULL DEFAULT 'manual',
                     -- seed | manual | document | url
    source_ref       TEXT,                   -- filename, URL, or bulletin number
    source_checksum  TEXT,                   -- sha256 of the source text
    effective_from   DATE NOT NULL,
    effective_to     DATE,
    status           TEXT NOT NULL DEFAULT 'draft',
                     -- draft | active | superseded | rejected
    notes            TEXT,
    created_by       TEXT NOT NULL DEFAULT 'system',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at     TIMESTAMPTZ,
    activated_by     TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

-- ---------------------------------------------------------------------------
-- Reference / master data
-- ---------------------------------------------------------------------------
CREATE TABLE countries (
    iso  TEXT PRIMARY KEY,             -- ISO-3166 alpha-2
    name TEXT NOT NULL
);

-- An importing country whose customs tariff this engine can compute.
CREATE TABLE jurisdictions (
    iso          TEXT PRIMARY KEY REFERENCES countries(iso),
    name         TEXT NOT NULL,
    authority    TEXT NOT NULL,        -- 'CBSA' | 'CBP'
    tariff_name  TEXT NOT NULL,        -- 'Customs Tariff' | 'HTSUS'
    currency     TEXT NOT NULL,        -- 'CAD' | 'USD'
    code_digits  INTEGER NOT NULL DEFAULT 10,
    schedule_url TEXT,
    notes        TEXT
);

CREATE TABLE departments (
    id    SERIAL PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    owner TEXT
);

CREATE TABLE trade_agreements (
    id              TEXT PRIMARY KEY,  -- e.g. 'CUSMA'
    name            TEXT NOT NULL,
    rules_of_origin TEXT,
    source_url      TEXT
);

CREATE TABLE trade_agreement_members (
    agreement_id TEXT REFERENCES trade_agreements(id),
    country_iso  TEXT REFERENCES countries(iso),
    PRIMARY KEY (agreement_id, country_iso)
);

-- Tariff treatments are the CBSA model generalized: a named column of the tariff
-- schedule (MFN, GPT, UST, CPTPT, CEUT, UKT ...) that a shipment claims when its
-- origin qualifies. The US schedule is expressed the same way (MFN / USMCA /
-- GSP), which is what lets one engine serve both.
CREATE TABLE tariff_treatments (
    jurisdiction_iso      TEXT NOT NULL REFERENCES jurisdictions(iso),
    code                  TEXT NOT NULL,      -- 'MFN', 'GPT', 'UST', 'CPTPT' ...
    name                  TEXT NOT NULL,
    treatment_no          INTEGER,            -- CBSA numeric treatment code (02, 10, 31 ...)
    agreement_id          TEXT REFERENCES trade_agreements(id),
    requires_origin_proof BOOLEAN NOT NULL DEFAULT true,
    proof_document        TEXT,               -- 'CUSMA certification of origin' ...
    is_default            BOOLEAN NOT NULL DEFAULT false,  -- fallback when nothing else applies
    rank                  INTEGER NOT NULL DEFAULT 100,    -- display order
    notes                 TEXT,
    PRIMARY KEY (jurisdiction_iso, code)
);

-- Which origin countries may claim which treatment, with effective dating (the
-- GPT withdrawal lists, accession dates, etc. are all date changes).
CREATE TABLE treatment_eligibility (
    id               SERIAL PRIMARY KEY,
    jurisdiction_iso TEXT NOT NULL,
    treatment_code   TEXT NOT NULL,
    country_iso      TEXT NOT NULL REFERENCES countries(iso),
    effective_from   DATE NOT NULL DEFAULT DATE '1900-01-01',
    effective_to     DATE,
    rule_version_id  INTEGER REFERENCES rule_versions(id),
    FOREIGN KEY (jurisdiction_iso, treatment_code)
        REFERENCES tariff_treatments(jurisdiction_iso, code),
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

-- A tariff item (CBSA: 10 digits; HTSUS: 10 digits). Descriptions are stable
-- reference text — the *rates* are what carry versioning, in tariff_rates.
CREATE TABLE hs_codes (
    jurisdiction_iso TEXT NOT NULL REFERENCES jurisdictions(iso),
    code             TEXT NOT NULL,
    description      TEXT NOT NULL,
    chapter          TEXT,
    section          TEXT,
    uom              TEXT,               -- statistical unit of measure
    notes            TEXT,
    source_url       TEXT,
    effective_from   DATE NOT NULL DEFAULT DATE '1900-01-01',
    effective_to     DATE,
    embedding        VECTOR(384),
    PRIMARY KEY (jurisdiction_iso, code)
);

-- The versioned rate table. One row per (item, treatment) per effective period.
-- duty = value*qty*ad_valorem + qty*specific_rate  (see rules/duty.py)
CREATE TABLE tariff_rates (
    id               SERIAL PRIMARY KEY,
    jurisdiction_iso TEXT NOT NULL,
    hs_code          TEXT NOT NULL,
    treatment_code   TEXT NOT NULL,
    ad_valorem       NUMERIC(6,4) NOT NULL DEFAULT 0,
    specific_rate    NUMERIC(10,4) NOT NULL DEFAULT 0,
    specific_uom     TEXT,               -- 'kg', 'pair', 'unit'
    effective_from   DATE NOT NULL,
    effective_to     DATE,
    rule_version_id  INTEGER REFERENCES rule_versions(id),
    notes            TEXT,
    FOREIGN KEY (jurisdiction_iso, hs_code) REFERENCES hs_codes(jurisdiction_iso, code),
    FOREIGN KEY (jurisdiction_iso, treatment_code)
        REFERENCES tariff_treatments(jurisdiction_iso, code),
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

-- Customs rulings / advance rulings / tribunal decisions — the citation source.
-- `id` stays globally unique so recommendations can FK it directly.
CREATE TABLE customs_rulings (
    id               TEXT PRIMARY KEY,      -- 'AR-2024-0117', 'NY N301245'
    jurisdiction_iso TEXT NOT NULL REFERENCES jurisdictions(iso),
    citation         TEXT NOT NULL,
    ruling_kind      TEXT NOT NULL DEFAULT 'advance_ruling',
                     -- advance_ruling | national_customs_ruling | tribunal | classification_opinion
    ruling_text      TEXT NOT NULL,
    hs_code          TEXT,                  -- the heading the ruling supports
    issued_on        DATE,
    source_url       TEXT,
    embedding        VECTOR(384),
    FOREIGN KEY (jurisdiction_iso, hs_code) REFERENCES hs_codes(jurisdiction_iso, code)
);

-- Defensible alternative classifications (self-referencing on hs_codes).
CREATE TABLE hs_alt_classifications (
    jurisdiction_iso TEXT NOT NULL,
    from_code        TEXT NOT NULL,
    to_code          TEXT NOT NULL,
    rationale        TEXT,
    ruling_id        TEXT REFERENCES customs_rulings(id),
    effective_from   DATE NOT NULL DEFAULT DATE '1900-01-01',
    effective_to     DATE,
    rule_version_id  INTEGER REFERENCES rule_versions(id),
    PRIMARY KEY (jurisdiction_iso, from_code, to_code),
    FOREIGN KEY (jurisdiction_iso, from_code) REFERENCES hs_codes(jurisdiction_iso, code),
    FOREIGN KEY (jurisdiction_iso, to_code)   REFERENCES hs_codes(jurisdiction_iso, code)
);

-- Additional duties that stack on top of the tariff-schedule rate: Canadian
-- surtax orders and SIMA anti-dumping / countervailing duties, US Section 301
-- and safeguard actions. Matched by origin + HS prefix. These often dominate the
-- duty math, so moving a good outside a measure's coverage is itself a lever.
CREATE TABLE trade_measures (
    id                     SERIAL PRIMARY KEY,
    jurisdiction_iso       TEXT NOT NULL REFERENCES jurisdictions(iso),
    kind                   TEXT NOT NULL,
                           -- surtax | sima_ad | sima_cvd | section_301 | safeguard
    name                   TEXT NOT NULL,
    authority_ref          TEXT,           -- 'SOR/2024-187', 'CBSA AD/1449', '9903.88.15'
    origin_iso             TEXT REFERENCES countries(iso),
    hs_prefix              TEXT NOT NULL,
    ad_valorem             NUMERIC(6,4) NOT NULL DEFAULT 0,
    specific_rate          NUMERIC(10,4) NOT NULL DEFAULT 0,
    survives_preference    BOOLEAN NOT NULL DEFAULT true,
                           -- a preferential treatment replaces the base rate but
                           -- normally does NOT remove the measure
    remission_available    BOOLEAN NOT NULL DEFAULT false,
    remission_ref          TEXT,
    effective_from         DATE NOT NULL,
    effective_to           DATE,
    rule_version_id        INTEGER REFERENCES rule_versions(id),
    source_url             TEXT,
    notes                  TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

-- Import taxes assessed at the border on the duty-paid value. In Canada this is
-- GST/HST (recoverable by a registrant as an input tax credit — a cash-flow cost,
-- not a margin cost) plus provincial tax in some cases. Modeled explicitly so the
-- landed-cost figure is honest about what is recoverable.
CREATE TABLE tax_rates (
    id               SERIAL PRIMARY KEY,
    jurisdiction_iso TEXT NOT NULL REFERENCES jurisdictions(iso),
    region_code      TEXT NOT NULL,        -- 'FED', 'ON', 'BC', 'QC' ...
    region_name      TEXT NOT NULL,
    kind             TEXT NOT NULL,        -- gst | hst | pst | qst | mpf | hmf
    rate             NUMERIC(6,4) NOT NULL,
    basis            TEXT NOT NULL DEFAULT 'duty_paid_value',
                     -- duty_paid_value | value_for_duty
    recoverable      BOOLEAN NOT NULL DEFAULT false,
    min_amount       NUMERIC(14,2),        -- fee floors (US MPF)
    max_amount       NUMERIC(14,2),        -- fee caps  (US MPF)
    effective_from   DATE NOT NULL,
    effective_to     DATE,
    rule_version_id  INTEGER REFERENCES rule_versions(id),
    notes            TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

-- Duty-relief / deferral programs (Canada: Duties Relief, Drawback, Bonded
-- Warehouse; US: FTZ, drawback). Eligibility is structural, so these surface as
-- candidate levers with a modeled recovery fraction rather than an automatic
-- saving.
CREATE TABLE relief_programs (
    id                 TEXT PRIMARY KEY,
    jurisdiction_iso   TEXT NOT NULL REFERENCES jurisdictions(iso),
    lever              TEXT NOT NULL,      -- maps to rules/levers.py
    name               TEXT NOT NULL,
    authority_ref      TEXT,
    recovery_fraction  NUMERIC(4,3) NOT NULL DEFAULT 1.000,
                       -- fraction of duty recoverable when the program applies
    applies_to_measures BOOLEAN NOT NULL DEFAULT false,
                       -- whether surtax/SIMA amounts are recoverable too
    requires_reexport  BOOLEAN NOT NULL DEFAULT false,
    min_annual_value   NUMERIC(14,2),
    effective_from     DATE NOT NULL DEFAULT DATE '1900-01-01',
    effective_to       DATE,
    rule_version_id    INTEGER REFERENCES rule_versions(id),
    source_url         TEXT,
    description        TEXT
);

-- ---------------------------------------------------------------------------
-- Rule ingestion — the local-LLM rule-update layer
-- ---------------------------------------------------------------------------
-- A source document (pasted bulletin, uploaded PDF, or an explicitly-requested
-- URL fetch) that the local model reads to propose rule changes.
CREATE TABLE rule_ingestions (
    id               SERIAL PRIMARY KEY,
    title            TEXT NOT NULL,
    source_kind      TEXT NOT NULL,        -- paste | file | url
    source_ref       TEXT,
    jurisdiction_iso TEXT REFERENCES jurisdictions(iso),
    raw_text         TEXT NOT NULL,
    checksum         TEXT NOT NULL,        -- sha256 — dedupes re-ingestion
    version_id       INTEGER REFERENCES rule_versions(id),
    status           TEXT NOT NULL DEFAULT 'parsed',
                     -- parsed | proposed | error
    error            TEXT,
    llm_provider     TEXT,
    llm_model        TEXT,
    created_by       TEXT NOT NULL DEFAULT 'admin',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One proposed change to reference data. This is the trust boundary for the
-- rule-update layer: the model may only ever produce rows *here*, never in the
-- rate tables. A change becomes real when a human approves it and the owning
-- version is activated.
CREATE TABLE rule_changes (
    id              SERIAL PRIMARY KEY,
    version_id      INTEGER NOT NULL REFERENCES rule_versions(id) ON DELETE CASCADE,
    ingestion_id    INTEGER REFERENCES rule_ingestions(id),
    target          TEXT NOT NULL,
                    -- tariff_rate | trade_measure | tax_rate | treatment_eligibility
                    -- | hs_code | alt_classification | ruling
    operation       TEXT NOT NULL DEFAULT 'upsert',   -- upsert | close
    payload         JSONB NOT NULL,       -- validated structured rule
    rationale       TEXT,                 -- model prose; never a figure we use
    source_excerpt  TEXT,                 -- the quoted span it came from
    validation      JSONB,                -- structural checks that passed/failed
    confidence      NUMERIC(4,3) NOT NULL DEFAULT 0,  -- structural, not model-stated
    status          TEXT NOT NULL DEFAULT 'proposed',
                    -- proposed | approved | rejected | applied
    review_notes    TEXT,
    reviewed_by     TEXT,
    reviewed_at     TIMESTAMPTZ,
    applied_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Admin/dev steering for the local model: extra instructions and worked examples
-- injected into prompts at request time. Lets the team teach the model house
-- rules without retraining or code changes.
CREATE TABLE model_guidance (
    id               SERIAL PRIMARY KEY,
    scope            TEXT NOT NULL,       -- extraction | explain | rule_ingest | classification
    title            TEXT NOT NULL,
    body             TEXT NOT NULL,
    jurisdiction_iso TEXT REFERENCES jurisdictions(iso),
    example_input    TEXT,
    example_output   TEXT,
    priority         INTEGER NOT NULL DEFAULT 100,   -- lower = injected first
    active           BOOLEAN NOT NULL DEFAULT true,
    created_by       TEXT NOT NULL DEFAULT 'admin',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Operational data (uploads, products, shipments, outputs)
-- ---------------------------------------------------------------------------
CREATE TABLE documents (
    id           SERIAL PRIMARY KEY,
    filename     TEXT NOT NULL,
    content_type TEXT,
    stored_path  TEXT,
    parsed_text  TEXT,
    status       TEXT NOT NULL DEFAULT 'parsed',  -- parsed | extracted | error
    uploaded_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE products (
    id               SERIAL PRIMARY KEY,
    sku              TEXT,
    description      TEXT,
    materials        TEXT,
    declared_value   NUMERIC(14,2),     -- per-unit value for duty
    sell_price       NUMERIC(14,2),     -- per-unit revenue (what the customer pays)
    freight_per_unit NUMERIC(14,2) NOT NULL DEFAULT 0,
    weight_kg        NUMERIC(12,3),
    unit_count       INTEGER NOT NULL DEFAULT 1,
    origin_iso       TEXT REFERENCES countries(iso),
    dest_iso         TEXT NOT NULL DEFAULT 'CA' REFERENCES jurisdictions(iso),
    province_code    TEXT,              -- tax region within the destination
    current_hs_code  TEXT,
    treatment_code   TEXT,              -- treatment currently claimed (NULL = default/MFN)
    department_id    INTEGER REFERENCES departments(id),
    document_id      INTEGER REFERENCES documents(id),
    status           TEXT NOT NULL DEFAULT 'extracted',
    embedding        VECTOR(384),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (dest_iso, current_hs_code) REFERENCES hs_codes(jurisdiction_iso, code),
    FOREIGN KEY (dest_iso, treatment_code)  REFERENCES tariff_treatments(jurisdiction_iso, code)
);

CREATE TABLE shipments (
    id         SERIAL PRIMARY KEY,
    ref        TEXT,
    mode       TEXT,                   -- ocean | air | truck | rail
    incoterm   TEXT,                   -- FOB | CIF | DDP ...
    origin_iso TEXT REFERENCES countries(iso),
    dest_iso   TEXT REFERENCES countries(iso),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE shipment_items (
    shipment_id INTEGER REFERENCES shipments(id),
    product_id  INTEGER REFERENCES products(id),
    quantity    INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (shipment_id, product_id)
);

-- Optimizer output. Dollar figures here are always produced by the deterministic
-- rules engine, never by the LLM.
CREATE TABLE recommendations (
    id               SERIAL PRIMARY KEY,
    product_id       INTEGER REFERENCES products(id),
    jurisdiction_iso TEXT REFERENCES jurisdictions(iso),
    as_of            DATE NOT NULL DEFAULT CURRENT_DATE,  -- rule date the math used
    lever            TEXT NOT NULL,       -- see backend/app/rules/levers.py
    from_hs          TEXT,
    to_hs            TEXT,
    from_treatment   TEXT,
    to_treatment     TEXT,
    current_duty     NUMERIC(14,2) NOT NULL,
    proposed_duty    NUMERIC(14,2) NOT NULL,
    saving           NUMERIC(14,2) NOT NULL,
    currency         TEXT NOT NULL DEFAULT 'CAD',
    rationale        TEXT,                -- LLM explanation (no final numbers)
    citation_id      TEXT REFERENCES customs_rulings(id),
    confidence       NUMERIC(4,3) NOT NULL DEFAULT 0,
    status           TEXT NOT NULL DEFAULT 'needs_review',
                     -- auto_approved | needs_review | broker_approved | rejected
                     -- | superseded (replaced by a newer optimization run; kept so
                     --   corrections/decision history is never destroyed)
    graph_path       JSONB,               -- the supporting path through the graph
    provenance       JSONB,               -- every rule/source behind the figures
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Finalized optimization plans: the locked-in outcome of a what-if session.
-- A plan snapshots the scenario (constraint overrides), the chosen lever, the
-- rules-engine duty math, and how the saving is split between customer (price
-- reduction) and company (margin uplift). Plans are the exportable artifact.
CREATE TABLE finalized_plans (
    id               SERIAL PRIMARY KEY,
    product_id       INTEGER REFERENCES products(id),
    jurisdiction_iso TEXT REFERENCES jurisdictions(iso),
    as_of            DATE NOT NULL DEFAULT CURRENT_DATE,
    lever            TEXT NOT NULL,
    from_hs          TEXT,
    to_hs            TEXT,
    from_treatment   TEXT,
    to_treatment     TEXT,
    scenario         JSONB NOT NULL,           -- overrides applied (origin, qty, dept, ...)
    current_duty     NUMERIC(14,2) NOT NULL,
    proposed_duty    NUMERIC(14,2) NOT NULL,
    saving           NUMERIC(14,2) NOT NULL,
    recoverable_tax_before NUMERIC(14,2),      -- GST/HST cash float, before
    recoverable_tax_after  NUMERIC(14,2),      -- ... and after
    customer_share   NUMERIC(4,3) NOT NULL,    -- fraction of saving passed to customer
    customer_benefit NUMERIC(14,2) NOT NULL,   -- price reduction (total)
    company_benefit  NUMERIC(14,2) NOT NULL,   -- margin uplift kept (total)
    revenue          NUMERIC(14,2),
    margin_before    NUMERIC(14,2),
    margin_after     NUMERIC(14,2),
    citation_id      TEXT REFERENCES customs_rulings(id),
    confidence       NUMERIC(4,3),
    graph_path       JSONB,
    provenance       JSONB,
    currency         TEXT NOT NULL DEFAULT 'CAD',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Stage 8: broker corrections feed a future fine-tuning set.
CREATE TABLE corrections (
    id                SERIAL PRIMARY KEY,
    recommendation_id INTEGER REFERENCES recommendations(id),
    decision          TEXT NOT NULL,   -- approve | reject | modify
    corrected_hs      TEXT,
    notes             TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
-- HNSW handles incremental inserts and needs no training data — good for a POC.
CREATE INDEX hs_codes_embedding_idx ON hs_codes
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX rulings_embedding_idx ON customs_rulings
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX products_embedding_idx ON products
    USING hnsw (embedding vector_cosine_ops);

CREATE INDEX recommendations_product_idx ON recommendations(product_id);
CREATE INDEX recommendations_status_idx  ON recommendations(status);
CREATE INDEX products_status_idx         ON products(status);

-- Rate lookups are always (jurisdiction, code, as-of-date).
CREATE INDEX tariff_rates_lookup_idx ON tariff_rates
    (jurisdiction_iso, hs_code, treatment_code, effective_from DESC);
CREATE INDEX trade_measures_lookup_idx ON trade_measures
    (jurisdiction_iso, origin_iso, hs_prefix, effective_from DESC);
CREATE INDEX tax_rates_lookup_idx ON tax_rates
    (jurisdiction_iso, region_code, effective_from DESC);
CREATE INDEX treatment_eligibility_lookup_idx ON treatment_eligibility
    (jurisdiction_iso, country_iso, effective_from DESC);
CREATE INDEX rule_changes_version_idx ON rule_changes(version_id, status);
CREATE INDEX rule_versions_status_idx ON rule_versions(status, effective_from DESC);
CREATE UNIQUE INDEX rule_ingestions_checksum_idx ON rule_ingestions(checksum);
CREATE INDEX model_guidance_scope_idx ON model_guidance(scope, active, priority);
