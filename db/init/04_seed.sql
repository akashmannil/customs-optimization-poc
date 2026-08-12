-- ===========================================================================
-- ILLUSTRATIVE reference data for the POC.
--
-- These HS headings, duty rates, FTA rates and rulings are *fabricated for
-- demonstration* and internally consistent so the duty math and lever logic can
-- be exercised end to end. They are NOT real CBP data and must not be used for
-- actual filing. (Mirrors the plan's disclaimer.)
-- ===========================================================================

-- ---- Countries ----
INSERT INTO countries (iso, name) VALUES
    ('US', 'United States'),
    ('CN', 'China'),
    ('VN', 'Vietnam'),
    ('MX', 'Mexico'),
    ('CA', 'Canada'),
    ('DE', 'Germany'),
    ('IN', 'India'),
    ('KH', 'Cambodia');

-- ---- Departments (internal product-group owners) ----
INSERT INTO departments (name, owner) VALUES
    ('Consumer Electronics', 'a.rivera'),
    ('Footwear',             'j.okafor'),
    ('Housewares',           's.tan');

-- ---- Trade agreements & membership ----
INSERT INTO trade_agreements (id, name, rules_of_origin) VALUES
    ('USMCA', 'United States–Mexico–Canada Agreement',
     'Goods must meet the product-specific rule of origin (tariff shift and/or regional value content) to claim preference.'),
    ('GSP',   'Generalized System of Preferences (illustrative)',
     'Goods wholly obtained or substantially transformed in a beneficiary country, meeting the 35% value-content test.');

INSERT INTO trade_agreement_members (agreement_id, country_iso) VALUES
    ('USMCA', 'US'), ('USMCA', 'MX'), ('USMCA', 'CA'),
    ('GSP', 'IN'), ('GSP', 'KH'), ('GSP', 'VN');

-- ---- HS codes (MFN duty as a fraction) ----
INSERT INTO hs_codes (code, description, duty_rate, chapter, section, notes) VALUES
    -- Chapter 85 — electrical machinery
    ('8471.30.01', 'Portable automatic data-processing machines (laptops), weight < 10 kg', 0.0000, '85', 'XVI', 'ADP machines are duty-free.'),
    ('8528.72.64', 'Reception apparatus for television, colour, with a video display (incorporating a tuner)', 0.0500, '85', 'XVI', 'Applies when the unit can receive broadcast TV signals.'),
    ('8528.52.00', 'Monitors capable of directly connecting to and designed for use with an ADP machine', 0.0000, '85', 'XVI', 'Duty-free when solely/principally used with an ADP machine and not a TV receiver.'),
    ('8517.13.00', 'Smartphones', 0.0000, '85', 'XVI', NULL),
    ('8504.40.95', 'Static converters (e.g. power adapters), other', 0.0000, '85', 'XVI', NULL),
    -- Chapter 64 — footwear
    ('6403.99.60', 'Footwear, leather uppers, rubber/plastic outer soles, other, valued not over $X', 0.0850, '64', 'XII', NULL),
    ('6403.99.90', 'Footwear, leather uppers, rubber/plastic outer soles, other, valued over $X', 0.1000, '64', 'XII', 'Higher rate tied to a per-pair value threshold.'),
    ('6404.11.90', 'Sports footwear, textile uppers, rubber/plastic soles', 0.2000, '64', 'XII', NULL),
    ('6404.19.20', 'Footwear with textile uppers, rubber/plastic soles, other', 0.0750, '64', 'XII', NULL),
    -- Chapter 39 — plastics
    ('3926.90.99', 'Other articles of plastics, n.e.s.', 0.0530, '39', 'VII', 'Residual basket heading — often over-broadly applied.'),
    ('3924.10.40', 'Tableware and kitchenware of plastics', 0.0340, '39', 'VII', 'Specific heading for plastic table/kitchen articles.'),
    -- Chapter 94 — furniture
    ('9403.30.80', 'Wooden furniture of a kind used in offices, other', 0.0000, '94', 'XX', NULL),
    ('9403.60.80', 'Wooden furniture, other', 0.0000, '94', 'XX', NULL),
    -- Chapter 61 — knit apparel
    ('6109.10.00', 'T-shirts, singlets, of cotton, knitted', 0.1650, '61', 'XI', NULL),
    ('6110.20.20', 'Sweaters/pullovers, of cotton, knitted', 0.1650, '61', 'XI', NULL);

-- Compound-rate example: ad-valorem + per-unit specific component.
UPDATE hs_codes SET specific_rate = 0.90 WHERE code = '6404.19.20';

-- ---- Trade remedies (Section 301-style surcharges; illustrative) ----
-- Remedy 1 covers only the 8528.72 breakout, so reclassifying the monitor to
-- 8528.52 escapes both the base rate AND the surcharge. Remedy 2 covers all of
-- chapter 39, so the plates' reclassification saves on the base rate only.
INSERT INTO trade_remedies (name, origin_iso, hs_prefix, rate, notes) VALUES
    ('Sec. 301 List A (illustrative)', 'CN', '8528.72', 0.0750,
     'Additional 7.5% on covered TV-reception apparatus of Chinese origin.'),
    ('Sec. 301 List B (illustrative)', 'CN', '39', 0.2500,
     'Additional 25% on covered plastics articles of Chinese origin.');

-- ---- Defensible alternative classifications ----
INSERT INTO hs_alt_classifications (from_code, to_code, rationale) VALUES
    ('8528.72.64', '8528.52.00',
     'A display lacking a TV tuner and principally used with an ADP machine is classified under 8528.52 (duty-free) rather than as a TV reception apparatus.'),
    ('6403.99.90', '6403.99.60',
     'When the per-pair declared value falls under the statutory threshold, the lower-rate breakout 6403.99.60 applies.'),
    ('3926.90.99', '3924.10.40',
     'Articles principally used as table/kitchenware are classified by their specific heading 3924.10 rather than the residual plastics basket 3926.90.'),
    ('6404.11.90', '6404.19.20',
     'Footwear not meeting the "sports footwear" criteria of 6404.11 falls to the lower-rate other-textile-upper breakout 6404.19.20.');

-- ---- Preferential (FTA) rates ----
INSERT INTO preferential_rates (agreement_id, hs_code, rate) VALUES
    ('USMCA', '6403.99.60', 0.0000),
    ('USMCA', '6403.99.90', 0.0000),
    ('USMCA', '9403.30.80', 0.0000),
    ('USMCA', '3924.10.40', 0.0000),
    ('GSP',   '3924.10.40', 0.0000),
    ('GSP',   '6404.19.20', 0.0000);

-- ---- Customs rulings (precedent + citation source) ----
INSERT INTO customs_rulings (id, citation, ruling_text, hs_code) VALUES
    ('NY N301245', 'NY N301245 (CBP, 2018)',
     'A flat-panel display without a television tuner, equipped with HDMI/DisplayPort inputs and principally used with automatic data-processing machines, is classified in subheading 8528.52.00, free of duty.',
     '8528.52.00'),
    ('HQ H123456', 'HQ H123456 (CBP, 2016)',
     'Men''s footwear with leather uppers and rubber outer soles, declared at a per-pair value below the statutory threshold, is properly classified under 6403.99.60.',
     '6403.99.60'),
    ('NY N287733', 'NY N287733 (CBP, 2017)',
     'Molded polypropylene plates and bowls of a kind used to serve food at the table are classified as tableware of plastics in 3924.10.40, not the residual basket provision 3926.90.99.',
     '3924.10.40'),
    ('NY N305012', 'NY N305012 (CBP, 2019)',
     'Casual footwear with textile uppers that does not meet the construction tests for "sports footwear" is classified under 6404.19.20.',
     '6404.19.20');

-- ---- Sample products + a shipment, so the dashboard/graph show data before any
-- upload. current_hs_code is deliberately a higher-duty heading that has a
-- defensible cheaper alternative and/or an FTA opportunity. ----
INSERT INTO products
    (sku, description, materials, declared_value, sell_price, freight_per_unit,
     weight_kg, unit_count, origin_iso, dest_iso, current_hs_code, department_id, status)
VALUES
    ('MON-27-4K',
     '27-inch 4K computer monitor, DisplayPort and HDMI inputs, no TV tuner, for use with desktop and laptop computers',
     'plastics housing, glass panel, electronic assemblies', 220.00, 329.00, 6.50,
     5.500, 500, 'CN', 'US', '8528.72.64',
     (SELECT id FROM departments WHERE name = 'Consumer Electronics'), 'extracted'),
    ('SHOE-LTHR-01',
     'Men''s leather dress shoes, leather uppers and rubber outer soles, declared at $58/pair',
     'leather upper, rubber sole', 58.00, 109.00, 1.20,
     0.900, 1200, 'MX', 'US', '6403.99.90',
     (SELECT id FROM departments WHERE name = 'Footwear'), 'extracted'),
    ('KIT-PLATE-6',
     'Set of 6 reusable polypropylene dinner plates for table service',
     'polypropylene', 18.00, 29.00, 0.40,
     1.200, 3000, 'CN', 'US', '3926.90.99',
     (SELECT id FROM departments WHERE name = 'Housewares'), 'extracted');

INSERT INTO shipments (ref, mode, incoterm, origin_iso, dest_iso) VALUES
    ('SHP-1001', 'ocean', 'FOB', 'CN', 'US'),
    ('SHP-1002', 'truck', 'DDP', 'MX', 'US');

INSERT INTO shipment_items (shipment_id, product_id, quantity)
SELECT s.id, p.id, p.unit_count
FROM shipments s
JOIN products p ON
    (s.ref = 'SHP-1001' AND p.sku IN ('MON-27-4K', 'KIT-PLATE-6')) OR
    (s.ref = 'SHP-1002' AND p.sku = 'SHOE-LTHR-01');
