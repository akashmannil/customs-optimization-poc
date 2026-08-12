import { useEffect, useState } from "react";
import { api, Plan } from "../api";
import { LEVER_LABELS, day, money, pct, signedMoney } from "../format";
import { Cited } from "./Provenance";

export function Plans() {
  const [plans, setPlans] = useState<Plan[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.plans().then(setPlans).catch((e) => setErr(String(e)));
  }, []);

  if (err) return <div className="error">{err}</div>;

  return (
    <div className="panel">
      <h2>Finalized plans</h2>
      <p className="hint">
        Locked-in scenarios with their negotiated customer/company split, each stamped with the
        date whose rules produced it. Every figure was re-derived server-side at finalize time —
        client-sent numbers are never trusted. The export is the audit artifact.
      </p>

      {!plans && <div className="skeleton" style={{ height: 160 }} />}
      {plans && plans.length === 0 && (
        <p className="empty">Nothing finalized yet — pick an option in the Optimizer.</p>
      )}
      {plans && plans.length > 0 && (
        <div className="table-wrap">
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
                <th className="num">Tax float Δ</th>
                <th>Rules as of</th>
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
                    {pl.to_hs && pl.to_hs !== pl.from_hs
                      ? `${pl.from_hs} → ${pl.to_hs}`
                      : pl.from_hs}
                    {pl.to_treatment !== pl.from_treatment && (
                      <div style={{ marginTop: 3 }}>
                        <span className="badge treatment">
                          {pl.from_treatment} → {pl.to_treatment}
                        </span>
                      </div>
                    )}
                  </td>
                  <td className="num pos" style={{ fontWeight: 600 }}>
                    <Cited sources={pl.provenance}>{money(pl.saving, pl.currency)}</Cited>
                  </td>
                  <td className="num">{money(pl.customer_benefit, pl.currency)}</td>
                  <td className="num">{money(pl.company_benefit, pl.currency)}</td>
                  <td className="num">
                    {pct(pl.customer_share, 0)} / {pct(1 - pl.customer_share, 0)}
                  </td>
                  <td className="num">{money(pl.margin_after, pl.currency)}</td>
                  <td className="num">
                    {pl.recoverable_tax_after != null && pl.recoverable_tax_before != null
                      ? signedMoney(
                          Number(pl.recoverable_tax_after) - Number(pl.recoverable_tax_before),
                          pl.currency,
                        )
                      : "—"}
                  </td>
                  <td className="muted">{day(pl.as_of)}</td>
                  <td>
                    <div className="row tight" style={{ flexWrap: "nowrap" }}>
                      <a className="btn ghost small" href={`/api/plans/${pl.id}/export`}>
                        XLSX
                      </a>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
