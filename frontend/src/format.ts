export const money = (v: number | null | undefined, ccy = "USD", decimals = 0) =>
  v == null
    ? "—"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: ccy,
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      }).format(Number(v));

// Unit prices where cents matter.
export const unitMoney = (v: number | null | undefined, ccy = "USD") => money(v, ccy, 2);

export const pct = (v: number | null | undefined) =>
  v == null ? "—" : `${(Number(v) * 100).toFixed(1)}%`;

export const LEVER_LABELS: Record<string, string> = {
  hs_reclassification: "HS reclassification",
  fta_origin_qualification: "FTA / origin",
  tariff_engineering: "Tariff engineering",
  first_sale_valuation: "First-sale valuation",
  de_minimis: "De minimis",
  duty_drawback: "Duty drawback",
  bonded_ftz_deferral: "Bonded / FTZ",
  consolidation_splitting: "Consolidation",
};

export const STATUS_LABELS: Record<string, string> = {
  auto_approved: "Auto-approved",
  needs_review: "Needs review",
  broker_approved: "Broker-approved",
  rejected: "Rejected",
  superseded: "Superseded",
};
