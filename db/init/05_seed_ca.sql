-- ===========================================================================
-- Canada — CBSA Customs Tariff (ILLUSTRATIVE).
--
-- Tariff items are 10 digits. Rates are seeded against two dated editions
-- (2025 and 2026) so the "as of" date control has a real change to show, and
-- against the surtax / SIMA / tax rule versions from 04_reference.sql.
--
-- Every rate below is fabricated. The structure — treatment columns, surtax
-- orders that survive a preference claim, SIMA duties, GST/HST on the duty-paid
-- value — mirrors how the real system works.
-- ===========================================================================

-- ---- Tariff items ----------------------------------------------------------
INSERT INTO hs_codes (jurisdiction_iso, code, description, chapter, section, uom, notes) VALUES
    -- Chapter 84/85 — machinery and electrical
    ('CA', '8471.30.00.00', 'Portable automatic data-processing machines, weight not exceeding 10 kg', '84', 'XVI', 'NMB',
     'ADP machines enter free under the MFN column.'),
    ('CA', '8528.52.00.00', 'Monitors capable of directly connecting to and designed for use with an automatic data-processing machine', '85', 'XVI', 'NMB',
     'Free when the display is solely or principally used with an ADP machine and cannot receive a broadcast signal.'),
    ('CA', '8528.72.00.00', 'Reception apparatus for television, colour, whether or not incorporating a radio-broadcast receiver', '85', 'XVI', 'NMB',
     'Applies when the unit incorporates a television tuner.'),
    ('CA', '8517.13.00.00', 'Smartphones', '85', 'XVI', 'NMB', NULL),
    ('CA', '8504.40.90.90', 'Static converters, other (power adapters)', '85', 'XVI', 'NMB', NULL),
    -- Chapter 64 — footwear
    ('CA', '6403.99.30.00', 'Footwear with outer soles of rubber or plastics and uppers of leather, other, for men, valued at not more than the statutory threshold per pair', '64', 'XII', 'PR', NULL),
    ('CA', '6403.99.90.00', 'Footwear with outer soles of rubber or plastics and uppers of leather, other', '64', 'XII', 'PR', NULL),
    ('CA', '6404.11.99.00', 'Sports footwear; tennis shoes, basketball shoes and the like, with textile uppers, other', '64', 'XII', 'PR', NULL),
    ('CA', '6404.19.90.00', 'Footwear with outer soles of rubber or plastics and textile uppers, other', '64', 'XII', 'PR',
     'The 2025 edition carried a per-pair specific component; the 2026 edition does not.'),
    -- Chapter 39 — plastics
    ('CA', '3926.90.99.90', 'Other articles of plastics, other, other', '39', 'VII', 'KGM',
     'Residual basket provision — frequently applied more broadly than General Rule 3(a) permits.'),
    ('CA', '3924.10.00.90', 'Tableware and kitchenware of plastics, other', '39', 'VII', 'KGM',
     'Specific provision for plastic table and kitchen articles.'),
    -- Chapter 94 — furniture
    ('CA', '9403.30.00.00', 'Wooden furniture of a kind used in offices', '94', 'XX', 'NMB', NULL),
    ('CA', '9403.60.10.90', 'Other wooden furniture, for domestic purposes, other', '94', 'XX', 'NMB', NULL),
    -- Chapter 61 — knitted apparel
    ('CA', '6109.10.00.00', 'T-shirts, singlets and other vests, of cotton, knitted or crocheted', '61', 'XI', 'DZN', NULL),
    ('CA', '6110.20.00.00', 'Sweaters, pullovers and similar articles, of cotton, knitted or crocheted', '61', 'XI', 'DZN', NULL),
    -- Chapter 72/76 — steel and aluminium (surtax + SIMA exposure)
    ('CA', '7208.51.00.10', 'Flat-rolled products of iron or non-alloy steel, hot-rolled, of a thickness exceeding 10 mm, plate', '72', 'XV', 'KGM',
     'Duty-free under the MFN column, but exposed to SIMA anti-dumping and countervailing duties.'),
    ('CA', '7208.52.00.00', 'Flat-rolled products of iron or non-alloy steel, hot-rolled, of a thickness of 4.75 mm or more but not exceeding 10 mm', '72', 'XV', 'KGM', NULL),
    ('CA', '7601.10.00.00', 'Aluminium, not alloyed, unwrought', '76', 'XV', 'KGM', NULL),
    -- Chapter 87 — vehicles
    ('CA', '8703.80.00.00', 'Motor cars and other motor vehicles principally designed for the transport of persons, with only electric motors for propulsion', '87', 'XVII', 'NMB',
     'Subject to the 2024 surtax order when of Chinese origin.'),
    ('CA', '8703.23.00.90', 'Motor cars with spark-ignition internal combustion piston engine, cylinder capacity exceeding 1,500 cc but not exceeding 3,000 cc, other', '87', 'XVII', 'NMB', NULL);

-- ---- Tariff rates: 2025 edition (superseded 2026-01-01) ---------------------
-- Only the items whose rates actually changed are carried in the 2025 edition
-- with a closing date; everything else was continued unchanged into 2026.
INSERT INTO tariff_rates
    (jurisdiction_iso, hs_code, treatment_code, ad_valorem, specific_rate, specific_uom,
     effective_from, effective_to, rule_version_id, notes)
SELECT 'CA', v.code, v.treatment, v.adv, v.spec, v.uom,
       DATE '2025-01-01', DATE '2026-01-01',
       (SELECT id FROM rule_versions WHERE label = 'CBSA-2025-01-01'), v.note
FROM (VALUES
    ('6404.19.90.00', 'MFN',   0.1750, 0.9000, 'PR', 'Compound rate: ad valorem plus a per-pair specific component.'),
    ('6404.19.90.00', 'GPT',   0.1600, 0.9000, 'PR', NULL),
    ('6404.19.90.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6404.19.90.00', 'CPTPT', 0.0800, 0.0000, NULL, NULL),
    ('3926.90.99.90', 'MFN',   0.0750, 0.0000, NULL, 'Reduced to 6.5% in the 2026 edition.'),
    ('8703.80.00.00', 'MFN',   0.0610, 0.0000, NULL, NULL)
) AS v(code, treatment, adv, spec, uom, note);

-- ---- Tariff rates: 2026 edition (in force) ---------------------------------
INSERT INTO tariff_rates
    (jurisdiction_iso, hs_code, treatment_code, ad_valorem, specific_rate, specific_uom,
     effective_from, rule_version_id, notes)
SELECT 'CA', v.code, v.treatment, v.adv, v.spec, v.uom,
       DATE '2026-01-01', (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01'), v.note
FROM (VALUES
    -- Electronics
    ('8471.30.00.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('8471.30.00.00', 'GT',    0.3500, 0.0000, NULL, NULL),
    ('8528.52.00.00', 'MFN',   0.0000, 0.0000, NULL, 'Free — ADP display.'),
    ('8528.52.00.00', 'GT',    0.3500, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'MFN',   0.0500, 0.0000, NULL, 'Television reception apparatus.'),
    ('8528.72.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'MXT',   0.0000, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'CEUT',  0.0000, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'UKT',   0.0000, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'CPTPT', 0.0000, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'GPT',   0.0300, 0.0000, NULL, NULL),
    ('8528.72.00.00', 'GT',    0.3500, 0.0000, NULL, NULL),
    ('8517.13.00.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('8504.40.90.90', 'MFN',   0.0000, 0.0000, NULL, NULL),
    -- Footwear
    ('6403.99.30.00', 'MFN',   0.1750, 0.0000, NULL, 'Lower-rate breakout tied to a per-pair value threshold.'),
    ('6403.99.30.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6403.99.30.00', 'MXT',   0.0000, 0.0000, NULL, NULL),
    ('6403.99.30.00', 'CPTPT', 0.0700, 0.0000, NULL, NULL),
    ('6403.99.30.00', 'GPT',   0.1600, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'MFN',   0.1800, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'MXT',   0.0000, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'CPTPT', 0.0720, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'GPT',   0.1600, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'LDCT',  0.0000, 0.0000, NULL, NULL),
    ('6404.11.99.00', 'MFN',   0.1800, 0.0000, NULL, NULL),
    ('6404.11.99.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6404.11.99.00', 'CPTPT', 0.0900, 0.0000, NULL, NULL),
    ('6404.11.99.00', 'GPT',   0.1600, 0.0000, NULL, NULL),
    ('6404.11.99.00', 'LDCT',  0.0000, 0.0000, NULL, NULL),
    ('6404.19.90.00', 'MFN',   0.1600, 0.0000, NULL, 'Per-pair specific component removed in the 2026 edition.'),
    ('6404.19.90.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6404.19.90.00', 'CPTPT', 0.0640, 0.0000, NULL, NULL),
    ('6404.19.90.00', 'GPT',   0.1400, 0.0000, NULL, NULL),
    ('6404.19.90.00', 'LDCT',  0.0000, 0.0000, NULL, NULL),
    -- Plastics
    ('3926.90.99.90', 'MFN',   0.0650, 0.0000, NULL, 'Reduced from 7.5% in the 2025 edition.'),
    ('3926.90.99.90', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('3926.90.99.90', 'MXT',   0.0000, 0.0000, NULL, NULL),
    ('3926.90.99.90', 'CEUT',  0.0000, 0.0000, NULL, NULL),
    ('3926.90.99.90', 'CPTPT', 0.0000, 0.0000, NULL, NULL),
    ('3926.90.99.90', 'GPT',   0.0500, 0.0000, NULL, NULL),
    ('3926.90.99.90', 'GT',    0.3500, 0.0000, NULL, NULL),
    ('3924.10.00.90', 'MFN',   0.0000, 0.0000, NULL, 'Free — specific provision for plastic tableware.'),
    ('3924.10.00.90', 'GT',    0.3500, 0.0000, NULL, NULL),
    -- Furniture
    ('9403.30.00.00', 'MFN',   0.0950, 0.0000, NULL, NULL),
    ('9403.30.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('9403.30.00.00', 'CEUT',  0.0000, 0.0000, NULL, NULL),
    ('9403.60.10.90', 'MFN',   0.0600, 0.0000, NULL, NULL),
    ('9403.60.10.90', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('9403.60.10.90', 'CEUT',  0.0000, 0.0000, NULL, NULL),
    -- Apparel
    ('6109.10.00.00', 'MFN',   0.1800, 0.0000, NULL, NULL),
    ('6109.10.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6109.10.00.00', 'LDCT',  0.0000, 0.0000, NULL, NULL),
    ('6109.10.00.00', 'GPT',   0.1800, 0.0000, NULL, 'No GPT reduction for this heading.'),
    ('6110.20.00.00', 'MFN',   0.1800, 0.0000, NULL, NULL),
    ('6110.20.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('6110.20.00.00', 'LDCT',  0.0000, 0.0000, NULL, NULL),
    -- Steel / aluminium
    ('7208.51.00.10', 'MFN',   0.0000, 0.0000, NULL, 'Free under MFN — the exposure here is SIMA, not the tariff.'),
    ('7208.51.00.10', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('7208.52.00.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('7208.52.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('7601.10.00.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('7601.10.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    -- Vehicles
    ('8703.80.00.00', 'MFN',   0.0610, 0.0000, NULL, NULL),
    ('8703.80.00.00', 'UST',   0.0000, 0.0000, NULL, NULL),
    ('8703.80.00.00', 'KRT',   0.0000, 0.0000, NULL, NULL),
    ('8703.80.00.00', 'CPTPT', 0.0000, 0.0000, NULL, NULL),
    ('8703.23.00.90', 'MFN',   0.0610, 0.0000, NULL, NULL),
    ('8703.23.00.90', 'UST',   0.0000, 0.0000, NULL, NULL)
) AS v(code, treatment, adv, spec, uom, note);

-- ---- Surtax orders ---------------------------------------------------------
-- Surtaxes stack on the tariff-schedule rate and are not removed by claiming a
-- preferential treatment. Escaping one by reclassifying out of its coverage is
-- therefore a much larger lever than the base-rate difference alone.
INSERT INTO trade_measures
    (jurisdiction_iso, kind, name, authority_ref, origin_iso, hs_prefix, ad_valorem,
     survives_preference, remission_available, remission_ref, effective_from,
     rule_version_id, notes)
SELECT 'CA', 'surtax', v.name, v.ref, v.origin, v.prefix, v.rate, true, v.remission, v.rref,
       DATE '2024-10-01', (SELECT id FROM rule_versions WHERE label = 'CBSA-SURTAX-2024-10-01'), v.note
FROM (VALUES
    ('Surtax Order — Chinese electric vehicles (illustrative)', 'SOR/2024-EV-illustrative', 'CN', '8703.80', 1.0000, true,
     'Remission framework for vehicles contracted before the order date',
     'A 100% surtax on the value for duty, applied in addition to the 6.1% MFN rate.'),
    ('Surtax Order — Chinese steel products (illustrative)', 'SOR/2024-STEEL-illustrative', 'CN', '72', 0.2500, true,
     'Remission available where no domestic substitute exists',
     'Applies across chapter 72 for goods of Chinese origin.'),
    ('Surtax Order — Chinese aluminium products (illustrative)', 'SOR/2024-ALU-illustrative', 'CN', '76', 0.2500, true,
     'Remission available where no domestic substitute exists', NULL),
    ('Surtax Order — Chinese television apparatus (illustrative)', 'SOR/2024-TV-illustrative', 'CN', '8528.72', 0.0750, false, NULL,
     'Covers only the 8528.72 breakout, so a display correctly classified in 8528.52 falls outside the order entirely.'),
    ('Surtax Order — Chinese plastics articles (illustrative)', 'SOR/2024-PLA-illustrative', 'CN', '3926.90', 0.2500, false, NULL,
     'Covers the residual plastics basket provision only.')
) AS v(name, ref, origin, prefix, rate, remission, rref, note);

-- ---- SIMA findings ---------------------------------------------------------
INSERT INTO trade_measures
    (jurisdiction_iso, kind, name, authority_ref, origin_iso, hs_prefix, ad_valorem,
     survives_preference, effective_from, rule_version_id, notes)
-- The finding names the 7208.51 breakout only, so plate that is genuinely of a
-- thickness covered by 7208.52 falls outside the subject goods.
SELECT 'CA', v.kind, v.name, v.ref, 'CN', '7208.51', v.rate, true,
       DATE '2025-03-01', (SELECT id FROM rule_versions WHERE label = 'CBSA-SIMA-2025-03-01'), v.note
FROM (VALUES
    ('sima_ad',  'Hot-rolled carbon steel plate — anti-dumping duty (illustrative)',
     'CITT NQ-2025-ILL / CBSA AD-1449', 0.4500,
     'Anti-dumping duty expressed as a percentage of the export price where no normal value is on file.'),
    ('sima_cvd', 'Hot-rolled carbon steel plate — countervailing duty (illustrative)',
     'CITT NQ-2025-ILL / CBSA CV-0158', 0.1200,
     'Countervailing duty offsetting subsidised exports.')
) AS v(kind, name, ref, rate, note);

-- ---- Import taxes ----------------------------------------------------------
-- GST/HST is assessed on the duty-paid value and is recoverable by a GST
-- registrant as an input tax credit — a working-capital cost, not a margin cost.
-- Provincial sales tax, where it applies at the border, is not recoverable.
INSERT INTO tax_rates
    (jurisdiction_iso, region_code, region_name, kind, rate, basis, recoverable,
     effective_from, rule_version_id, notes)
SELECT 'CA', v.region, v.rname, v.kind, v.rate, 'duty_paid_value', v.recov,
       DATE '2025-01-01', (SELECT id FROM rule_versions WHERE label = 'CRA-GST-HST-2025-01-01'), v.note
FROM (VALUES
    ('FED', 'Federal (GST-only provinces)', 'gst', 0.0500, true,
     'Applies in AB, BC, MB, NT, NU, QC, SK and YT; recoverable as an input tax credit.'),
    ('ON',  'Ontario',               'hst', 0.1300, true,  NULL),
    ('NS',  'Nova Scotia',           'hst', 0.1400, true,  NULL),
    ('NB',  'New Brunswick',         'hst', 0.1500, true,  NULL),
    ('NL',  'Newfoundland and Labrador', 'hst', 0.1500, true, NULL),
    ('PE',  'Prince Edward Island',  'hst', 0.1500, true,  NULL),
    ('BC',  'British Columbia',      'pst', 0.0700, false,
     'Provincial sales tax; generally self-assessed and not recoverable as an input tax credit.'),
    ('SK',  'Saskatchewan',          'pst', 0.0600, false, NULL),
    ('MB',  'Manitoba',              'pst', 0.0700, false, NULL),
    ('QC',  'Quebec',                'qst', 0.0997, false,
     'QST is recoverable by most registrants; modeled as non-recoverable here to keep the conservative case visible.'),
    ('AB',  'Alberta',               'pst', 0.0000, false, 'No provincial sales tax.')
) AS v(region, rname, kind, rate, recov, note);

-- ---- Duty relief / deferral programs ---------------------------------------
INSERT INTO relief_programs
    (id, jurisdiction_iso, lever, name, authority_ref, recovery_fraction,
     applies_to_measures, requires_reexport, min_annual_value, rule_version_id,
     source_url, description)
VALUES
    ('CA-DRP', 'CA', 'duty_relief_program', 'Duties Relief Program', 'Customs Tariff s.89',
     1.000, true, true, NULL, (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01'),
     'https://www.cbsa-asfc.gc.ca/publications/dm-md/d7/d7-4-1-eng.html',
     'Relieves duties and surtaxes at time of import on goods that will be re-exported in the same condition or after further processing. Requires a licence and audited inventory controls.'),
    ('CA-DRAWBACK', 'CA', 'duty_drawback', 'Duty Drawback', 'Customs Tariff s.113',
     1.000, true, true, NULL, (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01'),
     'https://www.cbsa-asfc.gc.ca/publications/dm-md/d7/d7-4-2-eng.html',
     'Refunds duties and surtaxes already paid on goods subsequently exported. Claims must be filed within four years of accounting.'),
    ('CA-BONDED', 'CA', 'bonded_warehouse_deferral', 'Customs Bonded Warehouse', 'Customs Tariff s.91',
     0.000, false, false, NULL, (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01'),
     'https://www.cbsa-asfc.gc.ca/publications/dm-md/d7/d7-4-4-eng.html',
     'Defers duty and GST until the goods are released for domestic consumption. The benefit is the financing cost of the deferred amount, not the duty itself.'),
    ('CA-REMISSION', 'CA', 'surtax_remission', 'Surtax remission', 'Order-in-council remission framework',
     1.000, true, false, NULL, (SELECT id FROM rule_versions WHERE label = 'CBSA-SURTAX-2024-10-01'),
     NULL,
     'Where a remission framework exists for a surtax order, an importer may apply for relief of the surtax on specific goods. Only surfaced when the matched measure is flagged as remission-eligible.');

-- ---- Advance rulings and tribunal decisions --------------------------------
INSERT INTO customs_rulings
    (id, jurisdiction_iso, citation, ruling_kind, ruling_text, hs_code, issued_on, source_url)
VALUES
    ('CA-AR-2024-0117', 'CA', 'Advance Ruling AR-2024-0117 (CBSA, 2024) — illustrative', 'advance_ruling',
     'A flat-panel display with HDMI and DisplayPort inputs, without a television tuner and of a kind solely or principally used with an automatic data-processing machine, is classified in tariff item 8528.52.00.00 and enters free of duty under the Most-Favoured-Nation Tariff.',
     '8528.52.00.00', DATE '2024-03-11', NULL),
    ('CA-NCR-2023-0442', 'CA', 'National Customs Ruling NCR-2023-0442 (CBSA, 2023) — illustrative', 'national_customs_ruling',
     'Moulded polypropylene plates and bowls of a kind used to serve food at the table are goods of tariff item 3924.10.00.90 as tableware of plastics, and are not classifiable in the residual provision 3926.90.99.90 by application of General Interpretative Rule 3(a).',
     '3924.10.00.90', DATE '2023-08-02', NULL),
    ('CA-CITT-AP-2022-014', 'CA', 'CITT Appeal AP-2022-014 — illustrative', 'tribunal',
     'Men''s footwear with leather uppers and rubber outer soles, declared at a value for duty per pair below the statutory threshold, falls within the lower-rate breakout of tariff item 6403.99.30.00.',
     '6403.99.30.00', DATE '2022-11-24', NULL),
    ('CA-AR-2025-0908', 'CA', 'Advance Ruling AR-2025-0908 (CBSA, 2025) — illustrative', 'advance_ruling',
     'Casual footwear with textile uppers that does not meet the construction tests for sports footwear in the Explanatory Notes to heading 64.04 is classified in tariff item 6404.19.90.00.',
     '6404.19.90.00', DATE '2025-01-30', NULL);

-- ---- Defensible alternative classifications --------------------------------
INSERT INTO hs_alt_classifications
    (jurisdiction_iso, from_code, to_code, rationale, ruling_id, rule_version_id)
VALUES
    ('CA', '8528.72.00.00', '8528.52.00.00',
     'A display lacking a television tuner and principally used with an automatic data-processing machine is a monitor of 8528.52, not reception apparatus for television.',
     'CA-AR-2024-0117', (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01')),
    ('CA', '3926.90.99.90', '3924.10.00.90',
     'Articles principally used as table or kitchenware are classified by the specific provision 3924.10 rather than the residual plastics basket, per General Interpretative Rule 3(a).',
     'CA-NCR-2023-0442', (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01')),
    ('CA', '6403.99.90.00', '6403.99.30.00',
     'Where the value for duty per pair falls under the statutory threshold, the lower-rate breakout applies.',
     'CA-CITT-AP-2022-014', (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01')),
    ('CA', '6404.11.99.00', '6404.19.90.00',
     'Footwear that fails the sports-footwear construction tests of 6404.11 falls to the other-textile-upper breakout.',
     'CA-AR-2025-0908', (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01')),
    ('CA', '7208.51.00.10', '7208.52.00.00',
     'Plate of a thickness of 4.75 mm to 10 mm falls outside the 7208.51 breakout named in the SIMA finding. Thickness is a measurable, auditable fact — confirm against the mill certificate before relying on this.',
     NULL, (SELECT id FROM rule_versions WHERE label = 'CBSA-2026-01-01'));
