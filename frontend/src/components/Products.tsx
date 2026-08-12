import { useCallback, useEffect, useState } from "react";
import { api, Product } from "../api";
import { money, rate } from "../format";
import { Recommendations } from "./Recommendations";
import { useCosting } from "../costing";

export function Products({ onOpenOptimizer }: { onOpenOptimizer: (id: number) => void }) {
  const { asOf, jurisdiction } = useCosting();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [scope, setScope] = useState<"all" | "current">("all");
  const [open, setOpen] = useState<Product | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    setProducts(null);
    api
      .products(asOf, scope === "current" ? jurisdiction : undefined)
      .then(setProducts)
      .catch((e) => setErr(String(e)));
  }, [asOf, jurisdiction, scope]);

  useEffect(load, [load]);

  async function expand(id: number) {
    setOpen(await api.product(id, asOf));
  }

  if (err) return <div className="error">{err}</div>;

  return (
    <>
      <div className="panel">
        <div className="row">
          <div>
            <h2>Products</h2>
            <p className="hint" style={{ margin: "4px 0 0" }}>
              The rate column shown is the one this line currently claims, at the rate in force
              on the selected date — not necessarily the best column available to it.
            </p>
          </div>
          <div className="spacer" />
          <span className="segmented">
            <button aria-pressed={scope === "all"} onClick={() => setScope("all")}>
              All
            </button>
            <button aria-pressed={scope === "current"} onClick={() => setScope("current")}>
              {jurisdiction} only
            </button>
          </span>
        </div>

        {!products && <div className="skeleton" style={{ height: 200, marginTop: 16 }} />}
        {products && products.length === 0 && <p className="empty">No products.</p>}
        {products && products.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Description</th>
                  <th>Dept</th>
                  <th>Route</th>
                  <th>Tariff item</th>
                  <th>Column</th>
                  <th className="num">Rate</th>
                  <th className="num">Value / unit</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {products.map((p) => (
                  <tr key={p.id}>
                    <td>{p.sku ?? `#${p.id}`}</td>
                    <td style={{ maxWidth: 260 }}>{p.description}</td>
                    <td>{p.department ?? "—"}</td>
                    <td className="graph-path">
                      {p.origin_iso} → {p.dest_iso}
                      {p.province_code ? ` (${p.province_code})` : ""}
                    </td>
                    <td className="mono">{p.current_hs_code ?? "—"}</td>
                    <td>
                      <span className="badge treatment">{p.treatment_code ?? "—"}</span>
                    </td>
                    <td className="num" title={p.rate_rule_version ?? undefined}>
                      {rate(p.current_duty_rate)}
                    </td>
                    <td className="num">{money(p.declared_value, p.currency ?? "CAD", 2)}</td>
                    <td>
                      <div className="row tight" style={{ flexWrap: "nowrap" }}>
                        <button className="btn ghost small" onClick={() => expand(p.id)}>
                          View
                        </button>
                        <button className="btn small" onClick={() => onOpenOptimizer(p.id)}>
                          Optimize
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {open && (
        <div className="panel">
          <div className="row">
            <h2>{open.sku ?? `#${open.id}`} — recommendations</h2>
            <div className="spacer" />
            <button className="btn ghost small" onClick={() => setOpen(null)}>
              Close
            </button>
          </div>
          <p className="hint">
            {open.description} · {open.current_hs_code} on the {open.treatment_code} column at{" "}
            {rate(open.current_duty_rate)}
            {open.rate_rule_version ? ` (${open.rate_rule_version})` : ""}
          </p>
          <Recommendations recs={open.recommendations ?? []} />
        </div>
      )}
    </>
  );
}
