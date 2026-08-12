// Thin typed client over the FastAPI backend (proxied at /api in dev).

export interface Recommendation {
  id: number;
  product_id: number;
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  current_duty: number;
  proposed_duty: number;
  saving: number;
  currency: string;
  rationale: string | null;
  citation_id: string | null;
  citation?: string | null;
  confidence: number;
  status: string;
  graph_path: { from: string; rel: string; to: string }[] | null;
  sku?: string;
  product_description?: string;
}

export interface Product {
  id: number;
  sku: string | null;
  description: string | null;
  materials: string | null;
  declared_value: number | null;
  sell_price: number | null;
  freight_per_unit: number;
  unit_count: number;
  origin_iso: string | null;
  dest_iso: string | null;
  current_hs_code: string | null;
  current_hs_description?: string | null;
  current_duty_rate?: number | null;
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
  department_id?: number | null;
}

export interface WhatIfBaseline {
  hs_code: string;
  hs_description: string | null;
  duty: number;
  remedies: string[];
  unit_price: number | null;
  revenue: number | null;
  landed: number;
  margin: number | null;
  margin_pct: number | null;
}

export interface WhatIfOption {
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  to_description: string | null;
  agreement: string | null;
  current_duty: number;
  proposed_duty: number;
  saving: number;
  currency: string;
  citation_id: string | null;
  confidence: number;
  status: string;
  rationale: string | null;
  graph_path: { from: string; rel: string; to: string }[] | null;
  customer_benefit: number;
  company_benefit: number;
  unit_price_delta: number;
  unit_price_after: number | null;
  margin_after: number | null;
  margin_pct_after: number | null;
  revenue_after: number | null;
}

export interface WhatIfResult {
  product: Product;
  scenario: { overrides: ScenarioOverrides; customer_share: number };
  baseline: WhatIfBaseline | null;
  options: WhatIfOption[];
}

export interface Plan {
  id: number;
  product_id: number;
  sku: string | null;
  product_description: string | null;
  department: string | null;
  lever: string;
  from_hs: string | null;
  to_hs: string | null;
  saving: number;
  customer_share: number;
  customer_benefit: number;
  company_benefit: number;
  margin_before: number | null;
  margin_after: number | null;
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

export interface Dashboard {
  products_count: number;
  recommendations_count: number;
  current_duty_total: number;   // portfolio-wide baseline incl. surcharges
  flagged_duty_total: number;   // duty on products that have findings
  portfolio_revenue: number;
  portfolio_margin: number;
  portfolio_margin_after_potential: number;
  priced_products: number;
  proposed_duty_total: number;
  total_potential_saving: number;
  captured_saving: number;
  pending_saving: number;
  products_with_opportunity: number;
  by_department: { department: string; products: number; saving: number }[];
  by_lever: { lever: string; count: number; saving: number }[];
  by_status: { status: string; count: number }[];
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
}
export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface Health {
  status: string;
  llm_provider: string;
  embed_provider: string;
  setup_complete?: boolean;
  hs_codes_embedded?: number;
  graph_nodes?: number;
  error?: string;
}

async function jget<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}
async function jpost<T>(url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export const api = {
  health: () => jget<Health>("/api/health"),
  dashboard: () => jget<Dashboard>("/api/dashboard"),
  products: () => jget<Product[]>("/api/products"),
  product: (id: number) => jget<Product>(`/api/products/${id}`),
  recommendations: (status?: string) =>
    jget<Recommendation[]>(`/api/recommendations${status ? `?status=${status}` : ""}`),
  graph: () => jget<GraphData>("/api/graph"),
  decide: (id: number, decision: string, notes?: string) =>
    jpost(`/api/recommendations/${id}/decision`, { decision, notes }),
  optimize: (id: number) => jpost<Recommendation[]>(`/api/products/${id}/optimize`),
  createProduct: (p: Record<string, unknown>) =>
    jpost<{ product: Product; recommendations: Recommendation[] }>("/api/products", p),
  whatIf: (id: number, overrides: ScenarioOverrides, customerShare: number, levers?: string[]) =>
    jpost<WhatIfResult>(`/api/products/${id}/whatif`, {
      overrides,
      customer_share: customerShare,
      levers,
    }),
  finalize: (
    id: number,
    overrides: ScenarioOverrides,
    customerShare: number,
    lever: string,
    toHs: string | null,
  ) =>
    jpost<{ plan: Plan; recommendations: Recommendation[] }>(`/api/products/${id}/finalize`, {
      overrides,
      customer_share: customerShare,
      lever,
      to_hs: toHs,
    }),
  plans: () => jget<Plan[]>("/api/plans"),
  countries: () => jget<Country[]>("/api/countries"),
  departments: () => jget<Department[]>("/api/departments"),
  upload: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const r = await fetch("/api/upload", { method: "POST", body: fd });
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
    return r.json() as Promise<{
      product: Product;
      extracted_fields: Record<string, unknown>;
      recommendations: Recommendation[];
    }>;
  },
};
