import { useEffect, useState } from "react";
import { api, Product } from "../api";
import { money, pct } from "../format";
import { Recommendations } from "./Recommendations";

export function Products({ onOpenOptimizer }: { onOpenOptimizer: (id: number) => void }) {
  const [products, setProducts] = useState<Product[]>([]);
  const [open, setOpen] = useState<Product | null>(null);
  const [err, setErr] = useState<string | null>(null);

  function load() {
    api.products().then(setProducts).catch((e) => setErr(String(e)));
  }
  useEffect(load, []);

  async function expand(id: number) {
    setOpen(await api.product(id));
  }

  if (err) return <div className="error">{err}</div>;

  return (
    <>
      <div className="panel">
        <h2>Products</h2>
        <table>
          <thead>
            <tr>
              <th>SKU</th>
              <th>Description</th>
              <th>Dept</th>
              <th>Origin → Dest</th>
              <th>Current HS</th>
              <th className="num">Rate</th>
              <th className="num">Value</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {products.map((p) => (
              <tr key={p.id}>
                <td>{p.sku ?? `#${p.id}`}</td>
                <td style={{ maxWidth: 280 }}>{p.description}</td>
                <td>{p.department ?? "—"}</td>
                <td className="graph-path">
                  {p.origin_iso} → {p.dest_iso}
                </td>
                <td className="graph-path">{p.current_hs_code ?? "—"}</td>
                <td className="num">{pct(p.current_duty_rate)}</td>
                <td className="num">{money(p.declared_value)}</td>
                <td>
                  <div className="row" style={{ flexWrap: "nowrap" }}>
                    <button className="btn ghost" onClick={() => expand(p.id)}>
                      View
                    </button>
                    <button className="btn" onClick={() => onOpenOptimizer(p.id)}>
                      Optimize
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {open && (
        <div className="panel">
          <div className="row">
            <h2 style={{ margin: 0 }}>
              {open.sku} — recommendations
            </h2>
            <div className="spacer" />
            <button className="btn ghost" onClick={() => setOpen(null)}>
              Close
            </button>
          </div>
          <p className="hint">
            {open.description} · current {open.current_hs_code} @ {pct(open.current_duty_rate)}
          </p>
          <Recommendations recs={open.recommendations ?? []} />
        </div>
      )}
    </>
  );
}
