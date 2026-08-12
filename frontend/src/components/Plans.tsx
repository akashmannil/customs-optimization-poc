import { useEffect, useState } from "react";
import { api, Plan } from "../api";
import { LEVER_LABELS, money, pct } from "../format";

export function Plans() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.plans().then(setPlans).catch((e) => setErr(String(e)));
  }, []);

  if (err) return <div className="error">{err}</div>;

  return (
    <div className="panel">
      <h2>Finalized plans</h2>
      <p className="hint">
        Locked-in scenarios with their negotiated customer/company split. Each plan is the
        exportable audit artifact.
      </p>
      {plans.length === 0 ? (
        <p className="muted">Nothing finalized yet — pick an option in the Optimizer.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>SKU</th>
              <th>Lever</th>
              <th>Change</th>
              <th className="num">Saving</th>
              <th className="num">Customer</th>
              <th className="num">Company</th>
              <th className="num">Split</th>
              <th className="num">Margin after</th>
              <th>Finalized</th>
              <th>Export</th>
            </tr>
          </thead>
          <tbody>
            {plans.map((pl) => (
              <tr key={pl.id}>
                <td>{pl.id}</td>
                <td>{pl.sku}</td>
                <td>
                  <span className="badge lever">{LEVER_LABELS[pl.lever] ?? pl.lever}</span>
                </td>
                <td className="graph-path">
                  {pl.from_hs}
                  {pl.to_hs && pl.to_hs !== pl.from_hs ? ` → ${pl.to_hs}` : ""}
                </td>
                <td className="num" style={{ color: "var(--green)", fontWeight: 650 }}>
                  {money(pl.saving)}
                </td>
                <td className="num">{money(pl.customer_benefit)}</td>
                <td className="num">{money(pl.company_benefit)}</td>
                <td className="num">{pct(pl.customer_share)} / {pct(1 - pl.customer_share)}</td>
                <td className="num">{money(pl.margin_after)}</td>
                <td className="muted">{new Date(pl.created_at).toLocaleString()}</td>
                <td>
                  <div className="row" style={{ flexWrap: "nowrap" }}>
                    <a className="btn ghost" href={`/api/plans/${pl.id}/export`}>
                      XLSX
                    </a>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
