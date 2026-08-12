const LOCALE = "en-CA";

/**
 * Currency display is deliberately NOT `narrowSymbol`. In en-CA that renders
 * both CAD and USD as a bare "$", which is precisely the confusion the
 * per-currency totals exist to prevent. The default display keeps the local
 * currency clean ("$18,750") and marks the foreign one ("US$18,750").
 */
export const money = (
  v: number | string | null | undefined,
  ccy = "CAD",
  decimals = 0,
) =>
  v == null
    ? "—"
    : new Intl.NumberFormat(LOCALE, {
        style: "currency",
        currency: ccy,
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      }).format(Number(v));

/** Unit prices, where cents matter. */
export const unitMoney = (v: number | string | null | undefined, ccy = "CAD") =>
  money(v, ccy, 2);

/** Signed, for deltas — the sign is the point. */
export const signedMoney = (v: number | string | null | undefined, ccy = "CAD") => {
  if (v == null) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${money(Math.abs(n), ccy)}`;
};

export const pct = (v: number | string | null | undefined, decimals = 1) =>
  v == null ? "—" : `${(Number(v) * 100).toFixed(decimals)}%`;

/** Duty rates read better without trailing zeros: 6.5% not 6.50%. */
export const rate = (v: number | string | null | undefined) => {
  if (v == null) return "—";
  const n = Number(v) * 100;
  return `${n % 1 === 0 ? n.toFixed(0) : n.toFixed(2).replace(/0$/, "")}%`;
};

export const num = (v: number | string | null | undefined) =>
  v == null ? "—" : new Intl.NumberFormat(LOCALE).format(Number(v));

export const day = (v: string | null | undefined) =>
  v ? new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium" }).format(new Date(v)) : "—";

export const today = () => new Date().toISOString().slice(0, 10);

export const LEVER_LABELS: Record<string, string> = {
  hs_reclassification: "Reclassification",
  tariff_treatment_claim: "Treatment claim",
  tariff_engineering: "Tariff engineering",
  origin_shift: "Origin shift",
  surtax_remission: "Surtax remission",
  sima_normal_value: "SIMA normal value",
  duty_relief_program: "Duties relief",
  duty_drawback: "Drawback",
  bonded_warehouse_deferral: "Bonded / FTZ",
  first_sale_valuation: "First-sale valuation",
  value_for_duty_deductions: "VFD deductions",
  de_minimis: "De minimis",
  consolidation_splitting: "Consolidation",
  gst_cashflow: "GST cash-flow",
};

export const STATUS_LABELS: Record<string, string> = {
  auto_approved: "Auto-approved",
  needs_review: "Needs review",
  broker_approved: "Broker-approved",
  rejected: "Rejected",
  superseded: "Superseded",
  draft: "Draft",
  active: "Active",
  proposed: "Proposed",
  approved: "Approved",
  applied: "Applied",
  error: "Error",
};

export const MEASURE_LABELS: Record<string, string> = {
  surtax: "Surtax order",
  sima_ad: "SIMA anti-dumping",
  sima_cvd: "SIMA countervailing",
  section_301: "Section 301",
  safeguard: "Safeguard",
};

export const TAX_LABELS: Record<string, string> = {
  gst: "GST",
  hst: "HST",
  pst: "PST",
  qst: "QST",
  mpf: "Merchandise processing fee",
  hmf: "Harbor maintenance fee",
};

export const TARGET_LABELS: Record<string, string> = {
  tariff_rate: "Tariff rate",
  trade_measure: "Trade measure",
  tax_rate: "Tax rate",
  treatment_eligibility: "Treatment eligibility",
  hs_code: "Tariff item",
  alt_classification: "Alternative classification",
  ruling: "Ruling",
};
