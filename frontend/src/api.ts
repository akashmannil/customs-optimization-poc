// Thin typed client over the FastAPI backend (proxied at /api in dev).
//
// Two parameters run through almost everything: `jurisdiction` (which tariff
// schedule applies) and `as_of` (which edition of the rules was in force). They
// are threaded here rather than defaulted per-call so a screen can never end up
// showing today's rates next to last year's figures.

export interface ProvenanceItem {
  kind: string;
  label?: string | null;
  reference?: string | null;
  detail?: string | null;
  rule_version?: string | null;
  effective_from?: string | null;
  url?: string | null;
  removed?: boolean;
  added?: boolean;
}

export interface GraphStep {
  from: string;
  rel: string;
  to: string;
}

export interface Recommendation {
  id: number;
  product_id: number;
  jurisdiction_iso: string | null;
  as_of: string;
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  from_treatment: string | null;
  to_treatment: string | null;
  current_duty: number;
  proposed_duty: number;
  saving: number;
  currency: string;
  rationale: string | null;
  citation_id: string | null;
  citation?: string | null;
  confidence: number;
  status: string;
  graph_path: GraphStep[] | null;
  provenance: ProvenanceItem[] | null;
  sku?: string;
  product_description?: string;
  origin_iso?: string | null;
  dest_iso?: string | null;
}

export interface Product {
  id: number;
  sku: string | null;
  description: string | null;
  materials: string | null;
  declared_value: number | null;
  sell_price: number | null;
  freight_per_unit: number;
  weight_kg?: number | null;
  unit_count: number;
  origin_iso: string | null;
  dest_iso: string | null;
  province_code: string | null;
  current_hs_code: string | null;
  treatment_code: string | null;
  current_hs_description?: string | null;
  current_duty_rate?: number | null;
  current_specific_rate?: number | null;
  rate_rule_version?: string | null;
  currency?: string | null;
  authority?: string | null;
  department?: string | null;
  department_id?: number | null;
  status: string;
  recommendations?: Recommendation[];
}

export interface ScenarioOverrides {
  declared_value?: number | null;
  sell_price?: number | null;
  freight_per_unit?: number | null;
  unit_count?: number | null;
  origin_iso?: string | null;
  dest_iso?: string | null;
  province_code?: string | null;
  current_hs_code?: string | null;
  treatment_code?: string | null;
  department_id?: number | null;
  reexport_share?: number | null;
  deferral_days?: number | null;
}

export interface MeasureCharge {
  kind: string;
  name: string;
  authority_ref: string | null;
  ad_valorem: number;
  amount: number;
  survives_preference: boolean;
  remission_available: boolean;
  rule_version: string | null;
  effective_from: string | null;
  url: string | null;
}

export interface DutyBreakdown {
  value_for_duty: number;
  treatment: string;
  ad_valorem: number;
  specific_rate: number;
  schedule_duty: number;
  measures_duty: number;
  total_duty: number;
  effective_rate: number;
  charges: MeasureCharge[];
}

export interface TaxCharge {
  kind: string;
  region_code: string;
  region_name: string;
  rate: number;
  amount: number;
  recoverable: boolean;
  basis: string;
  rule_version: string | null;
  note: string | null;
}

export interface TaxAssessment {
  total: number;
  recoverable: number;
  non_recoverable: number;
  charges: TaxCharge[];
}

export interface WhatIfBaseline {
  hs_code: string;
  hs_description: string | null;
  treatment: string;
  duty: number;
  duty_breakdown: DutyBreakdown;
  taxes: TaxAssessment;
  measures: string[];
  unit_price: number | null;
  rule_version: string | null;
  revenue: number | null;
  landed: number;
  margin: number | null;
  margin_pct: number | null;
  non_recoverable_tax: number;
  tax_float: number;
}

export interface WhatIfOption {
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  from_treatment: string | null;
  to_treatment: string | null;
  to_description: string | null;
  agreement: string | null;
  treatment_name: string | null;
  current_duty: number;
  proposed_duty: number;
  saving: number;
  currency: string;
  citation_id: string | null;
  confidence: number;
  status: string;
  rationale: string | null;
  graph_path: GraphStep[] | null;
  provenance: ProvenanceItem[] | null;
  duty_breakdown_after: DutyBreakdown | null;
  taxes_after: TaxAssessment;
  customer_benefit: number;
  company_benefit: number;
  unit_price_delta: number;
  unit_price_after: number | null;
  margin_after: number | null;
  margin_pct_after: number | null;
  revenue_after: number | null;
  tax_float_after: number | null;
  tax_float_delta: number | null;
}

export interface Jurisdiction {
  iso: string;
  name: string;
  authority: string;
  tariff_name: string;
  currency: string;
  code_digits: number;
  schedule_url: string | null;
  notes: string | null;
}

export interface Coverage {
  unpriced_items: string[];
  fell_back_to_default_treatment: boolean;
}

export interface WhatIfResult {
  product: Product;
  jurisdiction: Jurisdiction | null;
  currency: string;
  scenario: {
    overrides: ScenarioOverrides;
    assertions: Record<string, unknown>;
    customer_share: number;
    as_of: string;
  };
  coverage: Coverage;
  baseline: WhatIfBaseline | null;
  options: WhatIfOption[];
}

export interface Plan {
  id: number;
  product_id: number;
  jurisdiction_iso: string | null;
  as_of: string;
  sku: string | null;
  product_description: string | null;
  department: string | null;
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  from_treatment: string | null;
  to_treatment: string | null;
  saving: number;
  customer_share: number;
  customer_benefit: number;
  company_benefit: number;
  recoverable_tax_before: number | null;
  recoverable_tax_after: number | null;
  margin_before: number | null;
  margin_after: number | null;
  confidence: number | null;
  provenance: ProvenanceItem[] | null;
  currency: string;
  created_at: string;
}

export interface Country {
  iso: string;
  name: string;
}
export interface Department {
  id: number;
  name: string;
}
export interface Treatment {
  jurisdiction_iso: string;
  code: string;
  name: string;
  treatment_no: number | null;
  agreement_id: string | null;
  agreement_name: string | null;
  requires_origin_proof: boolean;
  proof_document: string | null;
  is_default: boolean;
  rules_of_origin: string | null;
  agreement_url: string | null;
  notes: string | null;
  eligible: boolean | null;
}
export interface TradeMeasure {
  id: number;
  jurisdiction_iso: string;
  kind: string;
  name: string;
  authority_ref: string | null;
  origin_iso: string | null;
  origin_name: string | null;
  hs_prefix: string;
  ad_valorem: number;
  survives_preference: boolean;
  remission_available: boolean;
  remission_ref: string | null;
  effective_from: string;
  effective_to: string | null;
  rule_version: string | null;
  source_url: string | null;
  notes: string | null;
}
export interface ReliefProgram {
  id: string;
  lever: string;
  name: string;
  authority_ref: string | null;
  recovery_fraction: number;
  applies_to_measures: boolean;
  requires_reexport: boolean;
  source_url: string | null;
  description: string | null;
  rule_version: string | null;
}
export interface TaxRegion {
  code: string;
  name: string;
}
export interface Lever {
  key: string;
  label: string;
  description: string;
  auto: boolean;
  category: string;
  jurisdictions: string[];
  always_review: boolean;
  requires: string[];
  available: boolean;
}

export interface CurrencyBlock {
  current_duty_total: number;
  portfolio_revenue: number;
  portfolio_margin: number;
  portfolio_landed: number;
  recoverable_tax_total: number;
  non_recoverable_tax_total: number;
  priced_products: number;
  products: number;
  flagged_duty_total: number;
  proposed_duty_total: number;
  total_potential_saving: number;
  captured_saving: number;
  pending_saving: number;
  products_with_opportunity: number;
  portfolio_margin_after_potential: number;
}

export interface Dashboard {
  as_of: string;
  products_count: number;
  recommendations_count: number;
  currencies: string[];
  currency: string;
  totals: CurrencyBlock;
  by_currency: Record<string, CurrencyBlock>;
  by_department: { department: string; currency: string; products: number; saving: number }[];
  by_lever: { lever: string; currency: string; count: number; saving: number }[];
  by_status: { status: string; count: number }[];
  by_jurisdiction: { jurisdiction: string; name: string; currency: string; products: number }[];
  active_rule_versions: {
    label: string;
    title: string;
    jurisdiction_iso: string | null;
    effective_from: string;
    status: string;
  }[];
}

export interface GraphNode {
  id: number;
  label: string;
  properties: Record<string, unknown>;
}
export interface GraphEdge {
  id: number;
  label: string;
  source: number;
  target: number;
  properties: Record<string, unknown>;
}
export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface LineOption {
  key: string;
  lever: string;
  to_hs: string | null;
  to_treatment: string | null;
  to_description: string | null;
  saving: number;
  proposed_duty: number;
  confidence: number;
  status: string;
  citation_id: string | null;
}
export interface OptionLine {
  product_id: number;
  sku: string | null;
  description: string | null;
  jurisdiction: string | null;
  origin_iso: string | null;
  department_id: number | null;
  currency: string;
  hs_code: string;
  treatment: string;
  duty: number;
  margin: number | null;
  tax_float: number | null;
  options: LineOption[];
}
export interface PortfolioOptions {
  as_of: string;
  lines: OptionLine[];
}

export interface GraphSelection {
  product_id: number;
  lever: string;
  to_hs?: string | null;
  to_treatment?: string | null;
}
export interface ImpactLine {
  product_id: number;
  sku: string | null;
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  to_treatment: string | null;
  currency: string;
  duty_before: number;
  duty_after: number;
  saving: number;
  customer_benefit: number;
  company_benefit: number;
  margin_before: number | null;
  margin_after: number | null;
  unit_price_after: number | null;
  confidence: number;
  status: string;
}
export interface BatchImpact {
  as_of: string;
  customer_share: number;
  currency: string | null;
  mixed_currency: boolean;
  lines: ImpactLine[];
  totals: {
    duty_before: number;
    duty_after: number;
    saving: number;
    customer_benefit: number;
    company_benefit: number;
    margin_before: number;
    margin_after: number;
    tax_float_before: number;
    tax_float_after: number;
    landed_before: number;
  };
}

// ---- Rule registry ---------------------------------------------------------
export interface RuleVersion {
  id: number;
  label: string;
  jurisdiction_iso: string | null;
  title: string;
  source_kind: string;
  source_ref: string | null;
  effective_from: string;
  effective_to: string | null;
  status: string;
  notes: string | null;
  created_by: string;
  created_at: string;
  activated_at: string | null;
  activated_by: string | null;
  change_count?: number;
  proposed_count?: number;
  approved_count?: number;
  applied_count?: number;
  changes?: RuleChange[];
}

export interface RuleValidation {
  schema_ok: boolean;
  references_ok?: boolean;
  has_effective_date?: boolean;
  has_authority_ref?: boolean;
  errors?: string[];
  reference_problems?: string[];
  grounding?: {
    checked: boolean;
    grounded: boolean | null;
    no_numeric_fields?: boolean;
    grounded_fields?: string[];
    ungrounded_fields?: string[];
    reason?: string;
  };
  applied?: Record<string, unknown>;
}

export interface RuleChange {
  id: number;
  version_id: number;
  ingestion_id: number | null;
  target: string;
  operation: string;
  payload: Record<string, unknown>;
  rationale: string | null;
  source_excerpt: string | null;
  validation: RuleValidation;
  confidence: number;
  status: string;
  review_notes: string | null;
  reviewed_by: string | null;
  created_at: string;
}

export interface RuleIngestion {
  id: number;
  title: string;
  source_kind: string;
  source_ref: string | null;
  jurisdiction_iso: string | null;
  status: string;
  error: string | null;
  llm_provider: string | null;
  llm_model: string | null;
  version_id: number | null;
  version_label?: string | null;
  version_status?: string | null;
  proposal_count?: number;
  text_length?: number;
  created_by: string;
  created_at: string;
  proposals?: RuleChange[];
}

export interface IngestResult {
  ingestion: RuleIngestion;
  version: RuleVersion | null;
  proposals: RuleChange[];
  duplicate: boolean;
  truncated?: boolean;
  summary?: { proposed: number; grounded: number; needs_attention: number };
  message: string;
}

export interface RulesConfig {
  llm_provider: string;
  llm_model: string;
  local_first: boolean;
  allow_remote_rule_fetch: boolean;
  fetch_allowlist: string[];
  max_source_chars: number;
  targets: string[];
}

export interface RuleDiff {
  jurisdiction: string;
  from: string;
  to: string;
  rates: {
    changed: {
      hs_code: string;
      treatment_code: string;
      from_ad_valorem: number;
      to_ad_valorem: number;
      from_specific: number;
      to_specific: number;
    }[];
    added: { hs_code: string; treatment_code: string; ad_valorem: number }[];
    removed: { hs_code: string; treatment_code: string; ad_valorem: number }[];
  };
  measures: { added: TradeMeasure[]; removed: TradeMeasure[] };
}

export interface TimelineEntry extends RuleVersion {
  applied_changes: number;
  targets: string[];
}

export interface Guidance {
  id: number;
  scope: string;
  title: string;
  body: string;
  jurisdiction_iso: string | null;
  example_input: string | null;
  example_output: string | null;
  priority: number;
  active: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface Health {
  status: string;
  llm_provider: string;
  embed_provider: string;
  local_first?: boolean;
  allow_remote_rule_fetch?: boolean;
  default_jurisdiction?: string;
  default_currency?: string;
  as_of?: string;
  setup_complete?: boolean;
  hs_codes_embedded?: number;
  graph_nodes?: number;
  active_rule_versions?: number;
  pending_rule_changes?: number;
  jurisdictions?: { iso: string; name: string; currency: string }[];
  error?: string;
}

// ---------------------------------------------------------------------------
function qs(params: Record<string, string | number | boolean | null | undefined>) {
  const entries = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== "");
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : "";
}

async function jget<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(await detail(r));
  return r.json();
}
async function jsend<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw new Error(await detail(r));
  return r.json();
}
/** FastAPI reports failures as {detail}; surface that instead of a bare status. */
async function detail(r: Response): Promise<string> {
  const text = await r.text();
  try {
    const parsed = JSON.parse(text);
    if (typeof parsed?.detail === "string") return parsed.detail;
  } catch {
    /* not JSON — fall through */
  }
  return `${r.status} ${text.slice(0, 300)}`;
}

export const api = {
  health: () => jget<Health>("/api/health"),

  dashboard: (asOf?: string, currency?: string) =>
    jget<Dashboard>(`/api/dashboard${qs({ as_of: asOf, currency })}`),

  products: (asOf?: string, jurisdiction?: string) =>
    jget<Product[]>(`/api/products${qs({ as_of: asOf, jurisdiction })}`),
  product: (id: number, asOf?: string) => jget<Product>(`/api/products/${id}${qs({ as_of: asOf })}`),
  createProduct: (p: Record<string, unknown>) =>
    jsend<{ product: Product; recommendations: Recommendation[] }>("POST", "/api/products", p),
  optimize: (id: number, asOf?: string) =>
    jsend<Recommendation[]>("POST", `/api/products/${id}/optimize${qs({ as_of: asOf })}`),

  recommendations: (status?: string) =>
    jget<Recommendation[]>(`/api/recommendations${qs({ status })}`),
  decide: (id: number, decision: string, notes?: string, correctedHs?: string) =>
    jsend("POST", `/api/recommendations/${id}/decision`, {
      decision,
      notes,
      corrected_hs: correctedHs,
    }),

  whatIf: (
    id: number,
    overrides: ScenarioOverrides,
    customerShare: number,
    levers: string[] | null,
    asOf?: string,
  ) =>
    jsend<WhatIfResult>("POST", `/api/products/${id}/whatif`, {
      overrides,
      customer_share: customerShare,
      levers,
      as_of: asOf || null,
    }),
  finalize: (
    id: number,
    overrides: ScenarioOverrides,
    customerShare: number,
    lever: string,
    toHs: string | null,
    toTreatment: string | null,
    asOf?: string,
  ) =>
    jsend<{ plan: Plan; recommendations: Recommendation[] }>("POST", `/api/products/${id}/finalize`, {
      overrides,
      customer_share: customerShare,
      lever,
      to_hs: toHs,
      to_treatment: toTreatment,
      as_of: asOf || null,
    }),

  plans: () => jget<Plan[]>("/api/plans"),

  graph: (jurisdiction?: string) => jget<GraphData>(`/api/graph${qs({ jurisdiction })}`),
  graphOptions: (asOf?: string, jurisdiction?: string) =>
    jget<PortfolioOptions>(`/api/graph/options${qs({ as_of: asOf, jurisdiction })}`),
  graphImpact: (selections: GraphSelection[], customerShare: number, asOf?: string) =>
    jsend<BatchImpact>("POST", "/api/graph/impact", {
      selections,
      customer_share: customerShare,
      as_of: asOf || null,
    }),

  jurisdictions: () =>
    jget<{ default: string; jurisdictions: Jurisdiction[] }>("/api/jurisdictions"),
  countries: () => jget<Country[]>("/api/countries"),
  departments: () => jget<Department[]>("/api/departments"),
  levers: (jurisdiction?: string) => jget<Lever[]>(`/api/levers${qs({ jurisdiction })}`),
  treatments: (jurisdiction?: string, origin?: string, asOf?: string) =>
    jget<Treatment[]>(`/api/treatments${qs({ jurisdiction, origin, as_of: asOf })}`),
  measures: (jurisdiction?: string, asOf?: string) =>
    jget<TradeMeasure[]>(`/api/measures${qs({ jurisdiction, as_of: asOf })}`),
  taxes: (jurisdiction?: string, asOf?: string) =>
    jget<{ jurisdiction: string; as_of: string; regions: TaxRegion[]; rates: TaxCharge[] }>(
      `/api/taxes${qs({ jurisdiction, as_of: asOf })}`,
    ),
  programs: (jurisdiction?: string, asOf?: string) =>
    jget<ReliefProgram[]>(`/api/programs${qs({ jurisdiction, as_of: asOf })}`),
  tariffItems: (jurisdiction?: string, asOf?: string, search?: string) =>
    jget<{ jurisdiction: string; as_of: string; items: Record<string, unknown>[] }>(
      `/api/tariff-items${qs({ jurisdiction, as_of: asOf, search })}`,
    ),

  // ---- rules console ----
  rulesConfig: () => jget<RulesConfig>("/api/rules/config"),
  ruleVersions: (status?: string, jurisdiction?: string) =>
    jget<RuleVersion[]>(`/api/rules/versions${qs({ status, jurisdiction })}`),
  ruleVersion: (id: number) => jget<RuleVersion>(`/api/rules/versions/${id}`),
  createRuleVersion: (body: Record<string, unknown>) =>
    jsend<RuleVersion>("POST", "/api/rules/versions", body),
  addRuleChange: (versionId: number, body: Record<string, unknown>) =>
    jsend<RuleChange>("POST", `/api/rules/versions/${versionId}/changes`, body),
  reviewRuleChange: (
    id: number,
    decision: "approve" | "reject",
    notes?: string,
    payload?: Record<string, unknown>,
  ) =>
    jsend<RuleChange>("POST", `/api/rules/changes/${id}/review`, {
      decision,
      review_notes: notes,
      reviewed_by: "admin",
      payload,
    }),
  activateVersion: (id: number) =>
    jsend<{ version: RuleVersion; applied_change_ids: number[] }>(
      "POST",
      `/api/rules/versions/${id}/activate`,
      { activated_by: "admin" },
    ),
  rollbackVersion: (id: number) =>
    jsend<{ version: RuleVersion; reverted_changes: number }>(
      "POST",
      `/api/rules/versions/${id}/rollback`,
    ),
  ruleTimeline: (jurisdiction?: string) =>
    jget<TimelineEntry[]>(`/api/rules/timeline${qs({ jurisdiction })}`),
  ruleDiff: (jurisdiction: string, left: string, right: string) =>
    jget<RuleDiff>(`/api/rules/diff${qs({ jurisdiction, left, right })}`),
  ingestions: () => jget<RuleIngestion[]>("/api/rules/ingestions"),
  ingestion: (id: number) => jget<RuleIngestion>(`/api/rules/ingestions/${id}`),
  ingestRules: (body: Record<string, unknown>) =>
    jsend<IngestResult>("POST", "/api/rules/ingest", body),
  ingestRuleFile: async (file: File, title: string, jurisdiction?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", title);
    if (jurisdiction) fd.append("jurisdiction_iso", jurisdiction);
    const r = await fetch("/api/rules/ingest/upload", { method: "POST", body: fd });
    if (!r.ok) throw new Error(await detail(r));
    return r.json() as Promise<IngestResult>;
  },

  // ---- model guidance ----
  guidance: (scope?: string, jurisdiction?: string) =>
    jget<Guidance[]>(`/api/guidance${qs({ scope, jurisdiction })}`),
  guidancePreview: (scope: string, jurisdiction?: string) =>
    jget<{ scope: string; jurisdiction: string | null; prompt_fragment: string }>(
      `/api/guidance/preview${qs({ scope, jurisdiction })}`,
    ),
  createGuidance: (body: Record<string, unknown>) =>
    jsend<Guidance>("POST", "/api/guidance", body),
  updateGuidance: (id: number, body: Record<string, unknown>) =>
    jsend<Guidance>("PATCH", `/api/guidance/${id}`, body),
  deleteGuidance: (id: number) => jsend<{ deleted: number }>("DELETE", `/api/guidance/${id}`),

  upload: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const r = await fetch("/api/upload", { method: "POST", body: fd });
    if (!r.ok) throw new Error(await detail(r));
    return r.json() as Promise<{
      document_id: number;
      product: Product;
      extracted_fields: Record<string, unknown>;
      // Decisions ingestion made on the operator's behalf: a rejected tariff
      // item, an assumed importing country, a classification inferred from the
      // description. Each changes every rate that follows.
      notes: string[];
      recommendations: Recommendation[];
    }>;
  },
};
