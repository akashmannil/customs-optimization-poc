import { useEffect, useState } from "react";
import { api, Health, Product } from "./api";
import { today } from "./format";
import { CostingProvider, useCosting } from "./costing";
import { ThemeToggle } from "./theme";
import { Dashboard } from "./components/Dashboard";
import { Upload } from "./components/Upload";
import { ReviewQueue } from "./components/ReviewQueue";
import { Products } from "./components/Products";
import { GraphExplorer } from "./components/GraphExplorer";
import { Workbench } from "./components/Workbench";
import { Plans } from "./components/Plans";
import { RulesConsole } from "./components/RulesConsole";

export type Tab =
  | "dashboard"
  | "upload"
  | "optimizer"
  | "review"
  | "products"
  | "graph"
  | "plans"
  | "rules";

const TABS: { key: Tab; label: string }[] = [
  { key: "dashboard", label: "Cost dashboard" },
  { key: "upload", label: "Upload" },
  { key: "optimizer", label: "Optimizer" },
  { key: "review", label: "Review queue" },
  { key: "products", label: "Products" },
  { key: "plans", label: "Finalized" },
  { key: "graph", label: "Knowledge graph" },
  { key: "rules", label: "Rules" },
];

function OptimizerHome({
  productId,
  onPick,
}: {
  productId: number | null;
  onPick: (id: number) => void;
}) {
  const { asOf } = useCosting();
  const [products, setProducts] = useState<Product[]>([]);
  useEffect(() => {
    api.products(asOf).then(setProducts).catch(() => {});
  }, [productId, asOf]);

  return (
    <>
      <div className="panel">
        <div className="row">
          <div>
            <h2>What-if workbench</h2>
            <p className="hint" style={{ margin: "4px 0 0" }}>
              Adjust the constraints, watch duty, tax, price and margin move, then finalize.
              Nothing is written until you do.
            </p>
          </div>
          <div className="spacer" />
          <select
            value={productId ?? ""}
            onChange={(e) => e.target.value && onPick(Number(e.target.value))}
            style={{ minWidth: 280 }}
          >
            <option value="">Select a product…</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.sku ?? `#${p.id}`} · {p.dest_iso} — {p.description?.slice(0, 50)}
              </option>
            ))}
          </select>
        </div>
      </div>
      {productId != null ? (
        <Workbench productId={productId} />
      ) : (
        <div className="panel">
          <p className="empty">Pick a product to open the workbench.</p>
        </div>
      )}
    </>
  );
}

function HealthChips({ health }: { health: Health | null }) {
  if (!health) {
    return (
      <span className="chip bad">
        <i className="dot" /> backend unreachable
      </span>
    );
  }
  return (
    <>
      <span
        className={`chip ${health.local_first ? "ok" : "warn"}`}
        title={
          health.local_first
            ? "Inference runs on this machine — no document or rule source leaves it."
            : `Using ${health.llm_provider}: document text leaves this machine. Use mock or ollama for local-first.`
        }
      >
        <i className="dot" />
        {health.local_first ? "local" : health.llm_provider}
      </span>
      {health.setup_complete ? (
        <span className="chip" title="Knowledge-graph nodes projected from the relational tables.">
          graph <b>{health.graph_nodes}</b>
        </span>
      ) : (
        <span className="chip warn">setup not run</span>
      )}
      {!!health.pending_rule_changes && (
        <span className="chip warn" title="Proposed rule changes awaiting review.">
          rules <b>{health.pending_rule_changes}</b>
        </span>
      )}
    </>
  );
}

/** The shell, inside the costing provider so it can read and set the basis. */
function Shell({ health }: { health: Health | null }) {
  const { asOf, setAsOf, jurisdiction, setJurisdiction, jurisdictions } = useCosting();
  const [tab, setTab] = useState<Tab>("dashboard");
  const [optimizerProduct, setOptimizerProduct] = useState<number | null>(null);

  const openInOptimizer = (id: number) => {
    setOptimizerProduct(id);
    setTab("optimizer");
  };

  const historical = asOf !== today();

  return (
    <>
      <header className="app-header">
        <div className="brand">
          <h1>Customs Optimization Engine</h1>
          <span className="sub">duty · tax · margin</span>
        </div>
        <div className="shell-controls">
          <span className="segmented" role="group" aria-label="Tariff schedule">
            {jurisdictions.map((j) => (
              <button
                key={j.iso}
                type="button"
                aria-pressed={jurisdiction === j.iso}
                title={`${j.name} — ${j.authority} ${j.tariff_name} (${j.currency})`}
                onClick={() => setJurisdiction(j.iso)}
              >
                {j.iso}
              </button>
            ))}
          </span>
          <label className="chip" title="Cost against the rules in force on this date.">
            as of
            <input
              type="date"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value || today())}
              style={{
                border: "none",
                background: "none",
                padding: 0,
                fontSize: 12,
                color: "inherit",
                width: 110,
              }}
            />
          </label>
          <HealthChips health={health} />
          <ThemeToggle />
        </div>
      </header>

      <nav className="tabs">
        {TABS.map((t) => (
          <button
            key={t.key}
            className={tab === t.key ? "active" : ""}
            onClick={() => setTab(t.key)}
          >
            {t.label}
            {t.key === "rules" && !!health?.pending_rule_changes && (
              <span className="count">{health.pending_rule_changes}</span>
            )}
          </button>
        ))}
      </nav>

      <main>
        {health && !health.setup_complete && (
          <div className="notice" style={{ marginBottom: 18 }}>
            Knowledge graph and embeddings are not initialized. Run{" "}
            <code>python -m app.scripts.setup</code> in <code>backend/</code>, then reload.
          </div>
        )}
        {historical && (
          <div className="notice" style={{ marginBottom: 18 }}>
            Costing against the rules in force on <b>{asOf}</b>. Figures below are what an entry
            accounted for on that date would have attracted — not today's rates.
          </div>
        )}

        <div className="view" key={`${tab}-${asOf}-${jurisdiction}`}>
          {tab === "dashboard" && <Dashboard />}
          {tab === "upload" && <Upload onOpenOptimizer={openInOptimizer} />}
          {tab === "optimizer" && (
            <OptimizerHome productId={optimizerProduct} onPick={setOptimizerProduct} />
          )}
          {tab === "review" && <ReviewQueue />}
          {tab === "products" && <Products onOpenOptimizer={openInOptimizer} />}
          {tab === "plans" && <Plans />}
          {tab === "graph" && <GraphExplorer />}
          {tab === "rules" && <RulesConsole />}
        </div>
      </main>

      <footer className="disclaimer">
        Tariff items, rates, tariff treatments, surtax and SIMA measures, taxes and rulings in
        this system are <b>illustrative demo data</b> — internally consistent so the duty math can
        be exercised end to end, but not real CBSA or CBP data. Nothing here is filing-grade;
        review by a licensed customs broker is required before any declaration is made.
      </footer>
    </>
  );
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  return (
    <CostingProvider defaultJurisdiction={health?.default_jurisdiction}>
      <Shell health={health} />
    </CostingProvider>
  );
}
