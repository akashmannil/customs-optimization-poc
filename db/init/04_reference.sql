-- ===========================================================================
-- Shared reference data: countries, jurisdictions, agreements, tariff
-- treatments and treatment eligibility, plus the baseline rule versions that
-- every seeded rate row is stamped with.
--
-- ILLUSTRATIVE DATA. The *structure* mirrors the real systems (CBSA tariff
-- treatment codes, CUSMA/CPTPP/CETA membership, US column-1/column-2), but every
-- rate, threshold and ruling in this POC is fabricated and internally consistent
-- so the duty math can be exercised end to end. It is NOT filing-grade data.
-- ===========================================================================

-- ---- Countries ----
INSERT INTO countries (iso, name) VALUES
    ('CA', 'Canada'),
    ('US', 'United States'),
    ('MX', 'Mexico'),
    ('CN', 'China'),
    ('VN', 'Vietnam'),
    ('IN', 'India'),
    ('KH', 'Cambodia'),
    ('BD', 'Bangladesh'),
    ('DE', 'Germany'),
    ('IT', 'Italy'),
    ('GB', 'United Kingdom'),
    ('JP', 'Japan'),
    ('KR', 'South Korea'),
    ('AU', 'Australia'),
    ('NZ', 'New Zealand'),
    ('IL', 'Israel'),
    ('CL', 'Chile'),
    ('TW', 'Taiwan');

-- ---- Jurisdictions (importing countries this engine can cost) ----
INSERT INTO jurisdictions (iso, name, authority, tariff_name, currency, code_digits, schedule_url, notes) VALUES
    ('CA', 'Canada', 'CBSA', 'Customs Tariff', 'CAD', 10,
     'https://www.cbsa-asfc.gc.ca/trade-commerce/tariff-tarif/2026/menu-eng.html',
     'Rates are organised by tariff treatment column. GST/HST applies on the duty-paid value and is recoverable by a registrant.'),
    ('US', 'United States', 'CBP', 'HTSUS', 'USD', 10,
     'https://hts.usitc.gov/',
     'Column 1 General (NTR) / Special (FTA) / Column 2. No federal VAT; MPF and HMF are user fees.');

-- ---- Departments (internal product-group owners) ----
INSERT INTO departments (name, owner) VALUES
    ('Consumer Electronics', 'a.rivera'),
    ('Footwear',             'j.okafor'),
    ('Housewares',           's.tan'),
    ('Industrial Steel',     'm.dubois');

-- ---- Baseline rule versions -------------------------------------------------
-- Two dated editions of the Canadian tariff are seeded so the "as of" control in
-- the UI has something real to show: the 2025 edition is superseded by the 2026
-- edition on 2026-01-01, and one heading's MFN rate genuinely changes between
-- them.
INSERT INTO rule_versions
    (label, jurisdiction_iso, title, source_kind, source_ref, effective_from, effective_to,
     status, notes, created_by, activated_at, activated_by)
VALUES
    ('CBSA-2025-01-01', 'CA', 'Customs Tariff 2025 (illustrative)', 'seed',
     'https://www.cbsa-asfc.gc.ca/trade-commerce/tariff-tarif/2025/menu-eng.html',
     DATE '2025-01-01', DATE '2026-01-01', 'superseded',
     'Prior-year edition, retained so historical entries can be re-costed at the rates in force on the date of accounting.',
     'system', now(), 'system'),

    ('CBSA-2026-01-01', 'CA', 'Customs Tariff 2026 (illustrative)', 'seed',
     'https://www.cbsa-asfc.gc.ca/trade-commerce/tariff-tarif/2026/menu-eng.html',
     DATE '2026-01-01', NULL, 'active',
     'Current edition. Chapter 39 plastics MFN reduced and the 6404 footwear breakout re-rated versus 2025.',
     'system', now(), 'system'),

    ('CBSA-SURTAX-2024-10-01', 'CA', 'Surtax orders — steel, aluminium, electric vehicles (illustrative)',
     'seed', 'SOR/2024-illustrative', DATE '2024-10-01', NULL, 'active',
     'Order-in-council surtaxes stack on the tariff-schedule rate and survive a preferential treatment claim.',
     'system', now(), 'system'),

    ('CBSA-SIMA-2025-03-01', 'CA', 'SIMA findings in force (illustrative)', 'seed',
     'CITT NQ-illustrative', DATE '2025-03-01', NULL, 'active',
     'Anti-dumping and countervailing duties under the Special Import Measures Act.',
     'system', now(), 'system'),

    ('CRA-GST-HST-2025-01-01', 'CA', 'GST/HST and provincial tax rates (illustrative)', 'seed',
     'Excise Tax Act — illustrative', DATE '2025-01-01', NULL, 'active',
     'Assessed on the duty-paid value at release. GST/HST is recoverable by a registrant as an input tax credit.',
     'system', now(), 'system'),

    ('CBP-HTS-2026', 'US', 'HTSUS 2026 (illustrative)', 'seed', 'https://hts.usitc.gov/',
     DATE '2026-01-01', NULL, 'active',
     'Column 1 General and Special rates.', 'system', now(), 'system'),

    ('CBP-301-2024-09-27', 'US', 'Section 301 action — China (illustrative)', 'seed',
     'USTR-illustrative', DATE '2024-09-27', NULL, 'active',
     'Additional ad-valorem duties on covered goods of Chinese origin.', 'system', now(), 'system');

-- ---- Trade agreements ----
INSERT INTO trade_agreements (id, name, rules_of_origin, source_url) VALUES
    ('CUSMA', 'Canada–United States–Mexico Agreement',
     'The good must satisfy the product-specific rule of origin (tariff shift and/or regional value content) and be supported by a certification of origin.',
     'https://www.international.gc.ca/trade-commerce/trade-agreements-accords-commerciaux/agr-acc/cusma-aceum/index.aspx'),
    ('CPTPP', 'Comprehensive and Progressive Agreement for Trans-Pacific Partnership',
     'Originating status via wholly obtained, produced exclusively from originating materials, or the product-specific rule; accumulation across parties is permitted.',
     'https://www.international.gc.ca/trade-commerce/trade-agreements-accords-commerciaux/agr-acc/cptpp-ptpgp/index.aspx'),
    ('CETA', 'Canada–European Union Comprehensive Economic and Trade Agreement',
     'Origin declaration on an invoice; product-specific rules with limited tolerance for non-originating materials.',
     'https://www.international.gc.ca/trade-commerce/trade-agreements-accords-commerciaux/agr-acc/ceta-aecg/index.aspx'),
    ('CUKTCA', 'Canada–United Kingdom Trade Continuity Agreement',
     'Continuity of CETA origin rules for goods of UK origin.', NULL),
    ('CKFTA', 'Canada–Korea Free Trade Agreement',
     'Product-specific rules of origin with a certification of origin.', NULL),
    ('CIFTA', 'Canada–Israel Free Trade Agreement',
     'Goods wholly obtained or sufficiently transformed in Israel.', NULL),
    ('GPT', 'General Preferential Tariff (unilateral)',
     'Beneficiary-country goods meeting the 35% qualifying-content rule, shipped directly to Canada.', NULL),
    ('LDCT', 'Least Developed Country Tariff (unilateral)',
     'Goods of a least-developed beneficiary meeting the 40% qualifying-content rule (with cumulation).', NULL),
    ('USMCA', 'United States–Mexico–Canada Agreement (US schedule)',
     'US-side implementation of the same agreement as CUSMA.', NULL),
    ('GSP', 'US Generalized System of Preferences (illustrative)',
     'Beneficiary-country goods meeting the 35% value-content test. Historically lapse-prone — modeled here for illustration.', NULL);

INSERT INTO trade_agreement_members (agreement_id, country_iso) VALUES
    ('CUSMA', 'CA'), ('CUSMA', 'US'), ('CUSMA', 'MX'),
    ('CPTPP', 'CA'), ('CPTPP', 'JP'), ('CPTPP', 'VN'), ('CPTPP', 'AU'),
    ('CPTPP', 'NZ'), ('CPTPP', 'MX'), ('CPTPP', 'CL'), ('CPTPP', 'GB'),
    ('CETA', 'CA'), ('CETA', 'DE'), ('CETA', 'IT'),
    ('CUKTCA', 'CA'), ('CUKTCA', 'GB'),
    ('CKFTA', 'CA'), ('CKFTA', 'KR'),
    ('CIFTA', 'CA'), ('CIFTA', 'IL'),
    ('GPT', 'VN'), ('GPT', 'IN'),
    ('LDCT', 'KH'), ('LDCT', 'BD'),
    ('USMCA', 'US'), ('USMCA', 'CA'), ('USMCA', 'MX'),
    ('GSP', 'IN'), ('GSP', 'KH');

-- ---- Tariff treatments -----------------------------------------------------
-- Canada. `treatment_no` is the code that appears on the B3/CAD accounting line.
INSERT INTO tariff_treatments
    (jurisdiction_iso, code, name, treatment_no, agreement_id, requires_origin_proof,
     proof_document, is_default, rank, notes)
VALUES
    ('CA', 'GT',    'General Tariff',                        1,  NULL,     false, NULL, false, 90,
     'Residual column for goods of countries entitled to no other treatment.'),
    ('CA', 'MFN',   'Most-Favoured-Nation Tariff',           2,  NULL,     false, NULL, true,  10,
     'The default column for WTO members.'),
    ('CA', 'GPT',   'General Preferential Tariff',           3,  'GPT',    true,
     'Form A / exporter statement of origin', false, 20,
     'Unilateral preference; beneficiary lists change by order-in-council.'),
    ('CA', 'LDCT',  'Least Developed Country Tariff',        4,  'LDCT',   true,
     'Exporter statement of origin', false, 21, NULL),
    ('CA', 'UST',   'United States Tariff (CUSMA)',          10, 'CUSMA',  true,
     'CUSMA certification of origin', false, 30, NULL),
    ('CA', 'MXT',   'Mexico Tariff (CUSMA)',                 11, 'CUSMA',  true,
     'CUSMA certification of origin', false, 31, NULL),
    ('CA', 'CEUT',  'Canada–European Union Tariff (CETA)',   21, 'CETA',   true,
     'Origin declaration on the invoice', false, 40, NULL),
    ('CA', 'KRT',   'Korea Tariff (CKFTA)',                  30, 'CKFTA',  true,
     'Certification of origin', false, 41, NULL),
    ('CA', 'CPTPT', 'CPTPP Tariff',                          31, 'CPTPP',  true,
     'Certification of origin (any of exporter, producer, importer)', false, 42, NULL),
    ('CA', 'UKT',   'United Kingdom Tariff (CUKTCA)',        33, 'CUKTCA', true,
     'Origin declaration on the invoice', false, 43, NULL),
    ('CA', 'CIAT',  'Canada–Israel Agreement Tariff',        9,  'CIFTA',  true,
     'Certification of origin', false, 44, NULL);

-- United States.
INSERT INTO tariff_treatments
    (jurisdiction_iso, code, name, treatment_no, agreement_id, requires_origin_proof,
     proof_document, is_default, rank, notes)
VALUES
    ('US', 'GEN',   'Column 2 (non-NTR)',                    NULL, NULL,    false, NULL, false, 90,
     'Applies to the small set of countries without normal trade relations.'),
    ('US', 'MFN',   'Column 1 General (NTR)',                NULL, NULL,    false, NULL, true,  10, NULL),
    ('US', 'USMCA', 'Column 1 Special — USMCA',              NULL, 'USMCA', true,
     'USMCA certification of origin', false, 30, NULL),
    ('US', 'GSP',   'Column 1 Special — GSP (illustrative)', NULL, 'GSP',   true,
     'GSP declaration', false, 40, 'Modeled for illustration; the real programme lapses and renews.');

-- ---- Treatment eligibility by origin country -------------------------------
-- MFN for everyone we model (Canada).
INSERT INTO treatment_eligibility (jurisdiction_iso, treatment_code, country_iso, rule_version_id)
SELECT 'CA', 'MFN', iso, (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01')
FROM countries WHERE iso <> 'CA';

-- Preferential treatments (Canada).
INSERT INTO treatment_eligibility
    (jurisdiction_iso, treatment_code, country_iso, effective_from, effective_to, rule_version_id)
VALUES
    ('CA', 'UST',   'US', DATE '2020-07-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'MXT',   'MX', DATE '2020-07-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CEUT',  'DE', DATE '2017-09-21', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CEUT',  'IT', DATE '2017-09-21', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'UKT',   'GB', DATE '2021-04-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'KRT',   'KR', DATE '2015-01-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CIAT',  'IL', DATE '1997-01-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CPTPT', 'VN', DATE '2019-01-14', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CPTPT', 'JP', DATE '2018-12-30', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CPTPT', 'AU', DATE '2018-12-30', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CPTPT', 'NZ', DATE '2018-12-30', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'CPTPT', 'MX', DATE '2018-12-30', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'GPT',   'VN', DATE '2015-01-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'GPT',   'IN', DATE '2015-01-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    -- A closed period: China graduated out of the GPT beneficiary list. Costing a
    -- 2014 entry still finds this row; costing anything after 2015-01-01 does not.
    ('CA', 'GPT',   'CN', DATE '1974-07-01', DATE '2015-01-01',
                          (SELECT id FROM rule_versions WHERE label='CBSA-2025-01-01')),
    ('CA', 'LDCT',  'KH', DATE '2003-01-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01')),
    ('CA', 'LDCT',  'BD', DATE '2003-01-01', NULL, (SELECT id FROM rule_versions WHERE label='CBSA-2026-01-01'));

-- MFN for everyone we model (United States).
INSERT INTO treatment_eligibility (jurisdiction_iso, treatment_code, country_iso, rule_version_id)
SELECT 'US', 'MFN', iso, (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026')
FROM countries WHERE iso <> 'US';

INSERT INTO treatment_eligibility
    (jurisdiction_iso, treatment_code, country_iso, effective_from, rule_version_id)
VALUES
    ('US', 'USMCA', 'CA', DATE '2020-07-01', (SELECT id FROM rule_versions WHERE label='CBP-HTS-2026')),
    ('US', 'USMCA', 'MX', DATE '2020-07-01', (SELECT id FROM rule_versions WHERE label='CBP-HTS-2026')),
    ('US', 'GSP',   'IN', DATE '2000-01-01', (SELECT id FROM rule_versions WHERE label='CBP-HTS-2026')),
    ('US', 'GSP',   'KH', DATE '2000-01-01', (SELECT id FROM rule_versions WHERE label='CBP-HTS-2026'));
