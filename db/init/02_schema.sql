-- Relational schema. The graph (03) mirrors a subset of these rows as nodes and
-- edges; the relational tables remain the system of record. Duty rates are
-- stored as fractions (0.085 == 8.5%).
--
-- Embedding columns are vector(384) to match the default `mock` embedding
-- provider. If you switch EMBED_PROVIDER to a model with a different native
-- dimension, change the dim here and re-create the volume (or have the provider
-- conform to 384 — see backend/app/llm/).

-- ---------------------------------------------------------------------------
-- Reference / master data
-- ---------------------------------------------------------------------------
CREATE TABLE countries (
    iso  TEXT PRIMARY KEY,             -- ISO-3166 alpha-2
    name TEXT NOT NULL
);

CREATE TABLE departments (
    id    SERIAL PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    owner TEXT
);

CREATE TABLE trade_agreements (
    id              TEXT PRIMARY KEY,  -- e.g. 'USMCA'
    name            TEXT NOT NULL,
    rules_of_origin TEXT
);

CREATE TABLE trade_agreement_members (
    agreement_id TEXT REFERENCES trade_agreements(id),
    country_iso  TEXT REFERENCES countries(iso),
    PRIMARY KEY (agreement_id, country_iso)
);

CREATE TABLE hs_codes (
    code          TEXT PRIMARY KEY,      -- HS / HTS heading
    description   TEXT NOT NULL,
    duty_rate     NUMERIC(6,4) NOT NULL, -- MFN ad-valorem rate as a fraction
    specific_rate NUMERIC(10,4) NOT NULL DEFAULT 0,
                  -- per-unit duty component in currency (compound rates:
                  -- duty = value*qty*duty_rate + qty*specific_rate)
    chapter       TEXT,
    section       TEXT,
    notes         TEXT,
    embedding     VECTOR(384)
);

-- Defensible alternative classifications (self-referencing on hs_codes).
CREATE TABLE hs_alt_classifications (
    from_code TEXT REFERENCES hs_codes(code),
    to_code   TEXT REFERENCES hs_codes(code),
    rationale TEXT,
    PRIMARY KEY (from_code, to_code)
);

-- Preferential (FTA / program) rates that override the MFN rate when origin and
-- rules-of-origin qualify.
CREATE TABLE preferential_rates (
    id           SERIAL PRIMARY KEY,
    agreement_id TEXT REFERENCES trade_agreements(id),
    hs_code      TEXT REFERENCES hs_codes(code),
    rate         NUMERIC(6,4) NOT NULL,
    UNIQUE (agreement_id, hs_code)
);

-- Trade remedies / additional tariffs (e.g. Section 301-style surcharges) that
-- stack on top of the base rate when the product's origin matches and its HS
-- code starts with hs_prefix. These often dominate the duty math for affected
-- origins, and reclassifying onto a line outside a remedy list is itself a
-- saving lever.
CREATE TABLE trade_remedies (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL,
    origin_iso TEXT REFERENCES countries(iso),
    hs_prefix  TEXT NOT NULL,
    rate       NUMERIC(6,4) NOT NULL,
    notes      TEXT
);

CREATE TABLE customs_rulings (
    id          TEXT PRIMARY KEY,      -- e.g. 'NY N301245'
    citation    TEXT NOT NULL,
    ruling_text TEXT NOT NULL,
    hs_code     TEXT REFERENCES hs_codes(code),  -- heading the ruling supports
    embedding   VECTOR(384)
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
    id              SERIAL PRIMARY KEY,
    sku             TEXT,
    description     TEXT,
    materials       TEXT,
    declared_value  NUMERIC(14,2),     -- per unit customs value, in DEFAULT_CURRENCY
    sell_price      NUMERIC(14,2),     -- per unit revenue (what the customer pays)
    freight_per_unit NUMERIC(14,2) NOT NULL DEFAULT 0,
    weight_kg       NUMERIC(12,3),
    unit_count      INTEGER NOT NULL DEFAULT 1,
    origin_iso      TEXT REFERENCES countries(iso),
    dest_iso        TEXT REFERENCES countries(iso),
    current_hs_code TEXT REFERENCES hs_codes(code),
    department_id   INTEGER REFERENCES departments(id),
    document_id     INTEGER REFERENCES documents(id),
    status          TEXT NOT NULL DEFAULT 'extracted',
    embedding       VECTOR(384),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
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
    id            SERIAL PRIMARY KEY,
    product_id    INTEGER REFERENCES products(id),
    lever         TEXT NOT NULL,       -- see backend/app/rules/levers.py
    from_hs       TEXT,
    to_hs         TEXT,
    current_duty  NUMERIC(14,2) NOT NULL,
    proposed_duty NUMERIC(14,2) NOT NULL,
    saving        NUMERIC(14,2) NOT NULL,
    currency      TEXT NOT NULL DEFAULT 'USD',
    rationale     TEXT,                -- LLM explanation (no final numbers)
    citation_id   TEXT REFERENCES customs_rulings(id),
    confidence    NUMERIC(4,3) NOT NULL DEFAULT 0,
    status        TEXT NOT NULL DEFAULT 'needs_review',
                  -- auto_approved | needs_review | broker_approved | rejected
                  -- | superseded (replaced by a newer optimization run; kept so
                  --   corrections/decision history is never destroyed)
    graph_path    JSONB,               -- the supporting path through the graph
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Finalized optimization plans: the locked-in outcome of a what-if session.
-- A plan snapshots the scenario (constraint overrides), the chosen lever, the
-- rules-engine duty math, and how the saving is split between customer (price
-- reduction) and company (margin uplift). Plans are the exportable artifact.
CREATE TABLE finalized_plans (
    id               SERIAL PRIMARY KEY,
    product_id       INTEGER REFERENCES products(id),
    lever            TEXT NOT NULL,
    from_hs          TEXT,
    to_hs            TEXT,
    scenario         JSONB NOT NULL,           -- overrides applied (origin, qty, dept, ...)
    current_duty     NUMERIC(14,2) NOT NULL,
    proposed_duty    NUMERIC(14,2) NOT NULL,
    saving           NUMERIC(14,2) NOT NULL,
    customer_share   NUMERIC(4,3) NOT NULL,    -- fraction of saving passed to customer
    customer_benefit NUMERIC(14,2) NOT NULL,   -- price reduction (total)
    company_benefit  NUMERIC(14,2) NOT NULL,   -- margin uplift kept (total)
    revenue          NUMERIC(14,2),
    margin_before    NUMERIC(14,2),
    margin_after     NUMERIC(14,2),
    citation_id      TEXT REFERENCES customs_rulings(id),
    confidence       NUMERIC(4,3),
    graph_path       JSONB,
    currency         TEXT NOT NULL DEFAULT 'USD',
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
