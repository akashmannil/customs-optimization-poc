-- ===========================================================================
-- Operational seed: a starting book of products (mostly Canadian imports, one
-- US import so the dual-jurisdiction path is exercised), a couple of shipments,
-- and the initial model guidance the local LLM is steered with.
--
-- Each product's current classification is deliberately a defensible-but-costly
-- one, so the optimizer has something real to find on first boot.
-- ===========================================================================

INSERT INTO products
    (sku, description, materials, declared_value, sell_price, freight_per_unit,
     weight_kg, unit_count, origin_iso, dest_iso, province_code, current_hs_code,
     treatment_code, department_id, status)
VALUES
    -- Classified as a TV receiver; it has no tuner, so 8528.52 is defensible and
    -- also escapes the 8528.72 surtax order entirely.
    ('MON-27-4K',
     '27-inch 4K computer monitor, DisplayPort and HDMI inputs, no TV tuner, for use with desktop and laptop computers',
     'plastics housing, glass panel, electronic assemblies', 300.00, 449.00, 8.50,
     5.500, 500, 'CN', 'CA', 'ON', '8528.72.00.00', 'MFN',
     (SELECT id FROM departments WHERE name = 'Consumer Electronics'), 'extracted'),

    -- Mexican origin: eligible for the Mexico Tariff under CUSMA, and the
    -- per-pair value supports the lower-rate breakout.
    ('SHOE-LTHR-01',
     'Men''s leather dress shoes, leather uppers and rubber outer soles, declared at $78/pair',
     'leather upper, rubber sole', 78.00, 149.00, 1.60,
     0.900, 1200, 'MX', 'CA', 'ON', '6403.99.90.00', 'MFN',
     (SELECT id FROM departments WHERE name = 'Footwear'), 'extracted'),

    -- Residual plastics basket: the specific tableware provision is free, and it
    -- also sits outside the 3926.90 surtax order.
    ('KIT-PLATE-6',
     'Set of 6 reusable polypropylene dinner plates for table service',
     'polypropylene', 24.00, 39.00, 0.55,
     1.200, 3000, 'CN', 'CA', 'BC', '3926.90.99.90', 'MFN',
     (SELECT id FROM departments WHERE name = 'Housewares'), 'extracted'),

    -- Vietnamese origin: CPTPP eligible but currently entered at MFN.
    ('SHOE-CANVAS-22',
     'Canvas casual lace-up shoes, textile uppers, vulcanised rubber outsoles, not reinforced for sport',
     'cotton canvas upper, rubber sole', 21.50, 44.00, 0.85,
     0.640, 4000, 'VN', 'CA', 'AB', '6404.11.99.00', 'MFN',
     (SELECT id FROM departments WHERE name = 'Footwear'), 'extracted'),

    -- Duty-free under MFN, but carrying SIMA anti-dumping and countervailing
    -- duties plus the chapter-72 surtax. The tariff rate is not the problem here.
    ('STEEL-PLT-12',
     'Hot-rolled carbon steel plate, 12 mm thickness, 2400 x 6000 mm, mill-certified',
     'hot-rolled carbon steel', 940.00, 1320.00, 65.00,
     1350.000, 260, 'CN', 'CA', 'ON', '7208.51.00.10', 'MFN',
     (SELECT id FROM departments WHERE name = 'Industrial Steel'), 'extracted'),

    -- Cotton knit apparel from a least-developed beneficiary, entered at MFN 18%
    -- when the LDCT column is free.
    ('TEE-CTN-BASIC',
     'Basic crew-neck cotton jersey T-shirt, 180 gsm, knitted',
     '100% cotton jersey', 4.20, 12.00, 0.22,
     0.180, 20000, 'KH', 'CA', 'ON', '6109.10.00.00', 'MFN',
     (SELECT id FROM departments WHERE name = 'Housewares'), 'extracted'),

    -- The one US import: same optimizer, different schedule and different
    -- additional-duty regime.
    ('MON-32-US',
     '32-inch 4K flat-panel display, HDMI and USB-C inputs, no television tuner, sold with a desktop docking station',
     'plastics housing, glass panel, electronic assemblies', 340.00, 519.00, 9.00,
     7.100, 350, 'CN', 'US', NULL, '8528.72.64.00', 'MFN',
     (SELECT id FROM departments WHERE name = 'Consumer Electronics'), 'extracted');

INSERT INTO shipments (ref, mode, incoterm, origin_iso, dest_iso) VALUES
    ('SHP-2001', 'ocean', 'FOB', 'CN', 'CA'),
    ('SHP-2002', 'truck', 'DDP', 'MX', 'CA'),
    ('SHP-2003', 'ocean', 'FOB', 'VN', 'CA'),
    ('SHP-2004', 'ocean', 'FOB', 'CN', 'US');

INSERT INTO shipment_items (shipment_id, product_id, quantity)
SELECT s.id, p.id, p.unit_count
FROM shipments s
JOIN products p ON
    (s.ref = 'SHP-2001' AND p.sku IN ('MON-27-4K', 'KIT-PLATE-6', 'STEEL-PLT-12')) OR
    (s.ref = 'SHP-2002' AND p.sku = 'SHOE-LTHR-01') OR
    (s.ref = 'SHP-2003' AND p.sku IN ('SHOE-CANVAS-22', 'TEE-CTN-BASIC')) OR
    (s.ref = 'SHP-2004' AND p.sku = 'MON-32-US');

-- ---- Model guidance --------------------------------------------------------
-- House rules the local model is steered with. These are editable from the
-- Rules console at runtime; nothing here can produce a number, only shape how
-- the model reads documents and writes justifications.
INSERT INTO model_guidance (scope, title, body, jurisdiction_iso, priority, created_by) VALUES
    ('extraction', 'Canadian invoices state value for duty in CAD',
     'Canadian commercial invoices normally state the selling price to the purchaser in Canada. Treat that as the declared value. If the invoice shows a currency other than CAD, record the value as stated and do not convert it — conversion is handled downstream.',
     'CA', 10, 'system'),
    ('extraction', 'Never infer a tariff item that is not written down',
     'Only populate hs_code_guess when a classification is explicitly printed on the document. A guess based on the description belongs to the retrieval stage, not to extraction.',
     NULL, 20, 'system'),
    ('explain', 'Cite the interpretative rule, not the outcome',
     'When justifying a reclassification, name the General Interpretative Rule or Explanatory Note that governs, and state the physical fact about the good that decides it (presence of a tuner, thickness, per-pair value). Do not describe the commercial benefit.',
     NULL, 10, 'system'),
    ('explain', 'Canadian preference claims need an origin proof',
     'For a Canadian tariff treatment claim, state which certification the importer must hold — a CUSMA certification of origin, a CETA origin declaration on the invoice, or an exporter statement of origin for GPT/LDCT — and note that direct shipment is a condition of the claim.',
     'CA', 20, 'system'),
    ('rule_ingest', 'Surtax orders are separate from the tariff schedule',
     'A surtax or SIMA finding is never a change to the tariff-schedule rate. Propose it as a trade_measure with its own authority reference and coverage prefix, and set survives_preference true unless the instrument says otherwise.',
     'CA', 10, 'system'),
    ('rule_ingest', 'Every proposed rule needs an effective date',
     'Read the coming-into-force date from the instrument itself. If no date is stated, leave effective_from null rather than assuming today — an undated proposal will be held back for a human to date.',
     NULL, 20, 'system');
