import { useEffect, useState } from "react";
import { api, Health, Product } from "./api";
import { Dashboard } from "./components/Dashboard";
import { Upload } from "./components/Upload";
import { ReviewQueue } from "./components/ReviewQueue";
import { Products } from "./components/Products";
import { GraphExplorer } from "./components/GraphExplorer";
import { Workbench } from "./components/Workbench";
import { Plans } from "./components/Plans";

export type Tab =
  | "dashboard"
  | "upload"
  | "optimizer"
  | "review"
  | "products"
  | "graph"
  | "plans";

const TABS: { key: Tab; label: string }[] = [
  { key: "dashboard", label: "Cost Dashboard" },
  { key: "upload", label: "Upload" },
  { key: "optimizer", label: "Optimizer" },
  { key: "review", label: "Review Queue" },
  { key: "products", label: "Products" },
  { key: "plans", label: "Finalized" },
  { key: "graph", label: "Knowledge Graph" },
];

function OptimizerHome({
  productId,
  onPick,
}: {
  productId: number | null;
  onPick: (id: number) => void;
}) {
  const [products, setProducts] = useState<Product[]>([]);
  useEffect(() => {
    api.products().then(setProducts).catch(() => {});
  }, [productId]);

  return (
    <>
      <div className="panel">
        <div className="row">
          <h2 style={{ margin: 0 }}>What-if workbench</h2>
          <span className="muted">
            Adjust constraints, watch duty / price / margin move, then finalize.
          </span>
          <div className="spacer" />
          <select
            value={productId ?? ""}
            onChange={(e) => e.target.value && onPick(Number(e.target.value))}
          >
            <option value="">Select a product…</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.sku ?? `#${p.id}`} — {p.description?.slice(0, 60)}
              </option>
            ))}
          </select>
        </div>
      </div>
      {productId != null && <Workbench productId={productId} />}
    </>
  );
}

export default function App() {
  const [tab, setTab] = useState<Tab>("dashboard");
  const [health, setHealth] = useState<Health | null>(null);
  const [optimizerProduct, setOptimizerProduct] = useState<number | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  const openInOptimizer = (id: number) => {
    setOptimizerProduct(id);
    setTab("optimizer");
  };

  return (
    <>
      <header className="app-header">
        <h1>Customs Optimization Engine</h1>
        <span className="sub">duty reduction · margin optimization</span>
        <span className="health">
          {health ? (
            <>
              LLM <b>{health.llm_provider}</b> · embeddings <b>{health.embed_provider}</b> ·{" "}
              {health.setup_complete ? (
                <>graph <b>{health.graph_nodes}</b> nodes</>
              ) : (
                <span style={{ color: "#fbbf24" }}>setup not run</span>
              )}
            </>
          ) : (
            <span style={{ color: "#fbbf24" }}>backend unreachable</span>
          )}
        </span>
      </header>

      <nav className="tabs">
        {TABS.map((t) => (
          <button
            key={t.key}
            className={tab === t.key ? "active" : ""}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <main>
        {health && !health.setup_complete && (
          <div className="notice" style={{ marginBottom: 16 }}>
            Knowledge graph / embeddings not initialized. Run{" "}
            <code>python -m app.scripts.setup</code> in the backend, then reload.
          </div>
        )}
        {tab === "dashboard" && <Dashboard />}
        {tab === "upload" && <Upload onOpenOptimizer={openInOptimizer} />}
        {tab === "optimizer" && (
          <OptimizerHome productId={optimizerProduct} onPick={setOptimizerProduct} />
        )}
        {tab === "review" && <ReviewQueue />}
        {tab === "products" && <Products onOpenOptimizer={openInOptimizer} />}
        {tab === "plans" && <Plans />}
        {tab === "graph" && <GraphExplorer />}
      </main>
    </>
  );
}
