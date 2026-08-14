-- ===========================================================================
-- United States — HTSUS (ILLUSTRATIVE).
--
-- Seeded so the engine can be exercised on both legs of a cross-border book of
-- business. The US schedule is expressed in the same treatment-column model as
-- the Canadian one: MFN is Column 1 General, USMCA/GSP are Column 1 Special,
-- GEN is Column 2.
--
-- Every rate below is fabricated.
-- ===========================================================================

INSERT INTO hs_codes (jurisdiction_iso, code, description, chapter, section, uom, notes) VALUES
    ('US', '8471.30.01.00', 'Portable automatic data-processing machines, weight not exceeding 10 kg', '84', 'XVI', 'No.',
     'ADP machines are duty-free under Column 1 General.'),
    ('US', '8528.52.00.00', 'Monitors capable of directly connecting to and designed for use with an automatic data-processing machine', '85', 'XVI', 'No.',
     'Free when solely or principally used with an ADP machine and not a television receiver.'),
    ('US', '8528.72.64.00', 'Reception apparatus for television, colour, with a flat panel screen, incorporating a tuner', '85', 'XVI', 'No.', NULL),
    ('US', '8517.13.00.00', 'Smartphones', '85', 'XVI', 'No.', NULL),
    ('US', '6403.99.60.00', 'Footwear, leather uppers, rubber or plastics outer soles, other, valued not over the statutory threshold', '64', 'XII', 'Prs.', NULL),
    ('US', '6403.99.90.00', 'Footwear, leather uppers, rubber or plastics outer soles, other, valued over the statutory threshold', '64', 'XII', 'Prs.', NULL),
    ('US', '6404.11.90.00', 'Sports footwear, textile uppers, rubber or plastics soles', '64', 'XII', 'Prs.', NULL),
    ('US', '6404.19.20.00', 'Footwear with textile uppers, rubber or plastics soles, other', '64', 'XII', 'Prs.',
     'Compound rate: ad valorem plus a per-pair specific component.'),
    ('US', '3926.90.99.89', 'Other articles of plastics, other', '39', 'VII', 'kg',
     'Residual basket provision.'),
    ('US', '3924.10.40.00', 'Tableware and kitchenware of plastics, other', '39', 'VII', 'kg', NULL),
    ('US', '9403.30.80.00', 'Wooden furniture of a kind used in offices, other', '94', 'XX', 'No.', NULL),
    ('US', '6109.10.00.40', 'T-shirts, singlets and other vests, of cotton, knitted', '61', 'XI', 'doz.', NULL);

INSERT INTO tariff_rates
    (jurisdiction_iso, hs_code, treatment_code, ad_valorem, specific_rate, specific_uom,
     effective_from, rule_version_id, notes)
SELECT 'US', v.code, v.treatment, v.adv, v.spec, v.uom,
       DATE '2026-01-01', (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026'), v.note
FROM (VALUES
    ('8471.30.01.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('8471.30.01.00', 'GEN',   0.3500, 0.0000, NULL, NULL),
    ('8528.52.00.00', 'MFN',   0.0000, 0.0000, NULL, 'Free — ADP display.'),
    ('8528.52.00.00', 'GEN',   0.3500, 0.0000, NULL, NULL),
    ('8528.72.64.00', 'MFN',   0.0500, 0.0000, NULL, NULL),
    ('8528.72.64.00', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('8528.72.64.00', 'GEN',   0.3500, 0.0000, NULL, NULL),
    ('8517.13.00.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('6403.99.60.00', 'MFN',   0.0850, 0.0000, NULL, NULL),
    ('6403.99.60.00', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'MFN',   0.1000, 0.0000, NULL, NULL),
    ('6403.99.90.00', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('6404.11.90.00', 'MFN',   0.2000, 0.0000, NULL, NULL),
    ('6404.11.90.00', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('6404.19.20.00', 'MFN',   0.0750, 0.9000, 'Prs.', NULL),
    ('6404.19.20.00', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('6404.19.20.00', 'GSP',   0.0000, 0.0000, NULL, NULL),
    ('3926.90.99.89', 'MFN',   0.0530, 0.0000, NULL, NULL),
    ('3926.90.99.89', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('3924.10.40.00', 'MFN',   0.0340, 0.0000, NULL, NULL),
    ('3924.10.40.00', 'USMCA', 0.0000, 0.0000, NULL, NULL),
    ('3924.10.40.00', 'GSP',   0.0000, 0.0000, NULL, NULL),
    ('9403.30.80.00', 'MFN',   0.0000, 0.0000, NULL, NULL),
    ('6109.10.00.40', 'MFN',   0.1650, 0.0000, NULL, NULL),
    ('6109.10.00.40', 'USMCA', 0.0000, 0.0000, NULL, NULL)
) AS v(code, treatment, adv, spec, uom, note);

-- ---- Section 301 actions ---------------------------------------------------
INSERT INTO trade_measures
    (jurisdiction_iso, kind, name, authority_ref, origin_iso, hs_prefix, ad_valorem,
     survives_preference, effective_from, rule_version_id, notes)
SELECT 'US', 'section_301', v.name, v.ref, 'CN', v.prefix, v.rate, true,
       DATE '2024-09-27', (SELECT id FROM rule_versions WHERE label = 'CBP-301-2024-09-27'), v.note
FROM (VALUES
    ('Section 301 List A (illustrative)', '9903.88.15', '8528.72', 0.0750,
     'Covers the 8528.72 breakout only — a display correctly classified in 8528.52 is outside the action.'),
    ('Section 301 List B (illustrative)', '9903.88.03', '39',      0.2500,
     'Covers chapter 39 broadly, so a plastics reclassification saves the base rate but not the additional duty.')
) AS v(name, ref, prefix, rate, note);

-- ---- User fees -------------------------------------------------------------
INSERT INTO tax_rates
    (jurisdiction_iso, region_code, region_name, kind, rate, basis, recoverable,
     min_amount, max_amount, effective_from, rule_version_id, notes)
SELECT 'US', 'FED', 'Federal', v.kind, v.rate, 'value_for_duty', false,
       v.minamt, v.maxamt, DATE '2026-01-01',
       (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026'), v.note
FROM (VALUES
    ('mpf', 0.003464, 32.71, 634.62,
     'Merchandise Processing Fee — ad valorem on the entered value, subject to a floor and a cap. Not recoverable.'),
    ('hmf', 0.001250, NULL::numeric, NULL::numeric,
     'Harbor Maintenance Fee — applies to ocean arrivals only. Modeled here on all lines for illustration.')
) AS v(kind, rate, minamt, maxamt, note);

INSERT INTO relief_programs
    (id, jurisdiction_iso, lever, name, authority_ref, recovery_fraction,
     applies_to_measures, requires_reexport, rule_version_id, source_url, description)
VALUES
    ('US-FTZ', 'US', 'bonded_warehouse_deferral', 'Foreign-Trade Zone', '19 CFR 146',
     0.000, false, false, (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026'), NULL,
     'Defers duty until goods leave the zone for domestic consumption, and permits inverted-tariff relief on manufactured articles. Benefit modeled as the financing cost of the deferred amount.'),
    ('US-DRAWBACK', 'US', 'duty_drawback', 'Duty Drawback', '19 USC 1313',
     0.990, false, true, (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026'), NULL,
     'Refunds 99% of duties, taxes and fees paid on imported merchandise that is subsequently exported or destroyed.'),
    ('US-FIRST-SALE', 'US', 'first_sale_valuation', 'First-sale valuation', '19 CFR 152 / Nissho Iwai',
     1.000, false, false, (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026'), NULL,
     'Permits declaring an earlier sale in a multi-tier transaction as the transaction value. Not available in Canada, where value for duty is based on the last sale to a purchaser in Canada.');

INSERT INTO customs_rulings
    (id, jurisdiction_iso, citation, ruling_kind, ruling_text, hs_code, issued_on, source_url)
VALUES
    ('US-NY-N301245', 'US', 'NY N301245 (CBP, 2018) — illustrative', 'classification_opinion',
     'A flat-panel display without a television tuner, equipped with HDMI and DisplayPort inputs and principally used with automatic data-processing machines, is classified in subheading 8528.52.00, free of duty.',
     '8528.52.00.00', DATE '2018-11-02', NULL),
    ('US-HQ-H123456', 'US', 'HQ H123456 (CBP, 2016) — illustrative', 'classification_opinion',
     'Men''s footwear with leather uppers and rubber outer soles, entered at a per-pair value below the statutory threshold, is properly classified under 6403.99.60.',
     '6403.99.60.00', DATE '2016-05-19', NULL),
    ('US-NY-N287733', 'US', 'NY N287733 (CBP, 2017) — illustrative', 'classification_opinion',
     'Moulded polypropylene plates and bowls of a kind used to serve food at the table are classified as tableware of plastics in 3924.10.40, not the residual basket provision 3926.90.99.',
     '3924.10.40.00', DATE '2017-07-06', NULL),
    ('US-NY-N305012', 'US', 'NY N305012 (CBP, 2019) — illustrative', 'classification_opinion',
     'Casual footwear with textile uppers that does not meet the construction tests for sports footwear is classified under 6404.19.20.',
     '6404.19.20.00', DATE '2019-02-14', NULL);

INSERT INTO hs_alt_classifications
    (jurisdiction_iso, from_code, to_code, rationale, ruling_id, rule_version_id)
VALUES
    ('US', '8528.72.64.00', '8528.52.00.00',
     'A display lacking a television tuner and principally used with an ADP machine is classified under 8528.52 rather than as reception apparatus for television.',
     'US-NY-N301245', (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026')),
    ('US', '6403.99.90.00', '6403.99.60.00',
     'When the per-pair entered value falls under the statutory threshold, the lower-rate breakout applies.',
     'US-HQ-H123456', (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026')),
    ('US', '3926.90.99.89', '3924.10.40.00',
     'Articles principally used as table or kitchenware are classified by their specific heading rather than the residual plastics basket.',
     'US-NY-N287733', (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026')),
    ('US', '6404.11.90.00', '6404.19.20.00',
     'Footwear not meeting the sports-footwear criteria of 6404.11 falls to the lower-rate other-textile-upper breakout.',
     'US-NY-N305012', (SELECT id FROM rule_versions WHERE label = 'CBP-HTS-2026'));
