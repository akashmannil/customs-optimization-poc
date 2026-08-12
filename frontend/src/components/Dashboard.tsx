import { useEffect, useState } from "react";
import { api, Dashboard as DashboardData } from "../api";
import { money, LEVER_LABELS, STATUS_LABELS } from "../format";

export function Dashboard() {
  const [d, setD] = useState<DashboardData | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.dashboard().then(setD).catch((e) => setErr(String(e)));
  }, []);

  if (err) return <div className="error">{err}</div>;
  if (!d) return <p className="muted">Loading…</p>;

  const maxDept = Math.max(1, ...d.by_department.map((x) => x.saving));

  return (
    <>
      <div className="cards">
        <div className="card">
          <div className="k">Current duty (all products)</div>
          <div className="v">{money(d.current_duty_total)}</div>
          <div className="muted" style={{ fontSize: 12 }}>
            incl. trade-remedy surcharges, across {d.products_count} products
          </div>
        </div>
        <div className="card">
          <div className="k">Potential savings</div>
          <div className="v green">{money(d.total_potential_saving)}</div>
          <div className="muted" style={{ fontSize: 12 }}>
            {d.products_with_opportunity} products with opportunities
          </div>
        </div>
        <div className="card">
          <div className="k">Auto-approved</div>
          <div className="v green">{money(d.captured_saving)}</div>
          <div className="muted" style={{ fontSize: 12 }}>passed the rules engine</div>
        </div>
        <div className="card">
          <div className="k">Awaiting broker review</div>
          <div className="v amber">{money(d.pending_saving)}</div>
          <div className="muted" style={{ fontSize: 12 }}>below confidence threshold</div>
        </div>
      </div>

      <div className="cards" style={{ marginTop: 16, gridTemplateColumns: "repeat(3, 1fr)" }}>
        <div className="card">
          <div className="k">Portfolio revenue</div>
          <div className="v">{money(d.portfolio_revenue)}</div>
          <div className="muted" style={{ fontSize: 12 }}>
            {d.priced_products} priced products
          </div>
        </div>
        <div className="card">
          <div className="k">Portfolio margin (current)</div>
          <div className="v">{money(d.portfolio_margin)}</div>
          <div className="muted" style={{ fontSize: 12 }}>after duty incl. surcharges</div>
        </div>
        <div className="card">
          <div className="k">Margin ceiling if captured</div>
          <div className="v green">{money(d.portfolio_margin_after_potential)}</div>
          <div className="muted" style={{ fontSize: 12 }}>
            tune the customer/company split per product in the Optimizer
          </div>
        </div>
      </div>

      <div className="panel">
        <h2>Savings by department</h2>
        <p className="hint">Headline uses each product's single best recommendation.</p>
        <table>
          <thead>
            <tr>
              <th>Department</th>
              <th className="num">Products</th>
              <th>Potential saving</th>
              <th className="num">Amount</th>
            </tr>
          </thead>
          <tbody>
            {d.by_department.map((row) => (
              <tr key={row.department}>
                <td>{row.department}</td>
                <td className="num">{row.products}</td>
                <td style={{ width: "45%" }}>
                  <div className="bar">
                    <span style={{ width: `${(row.saving / maxDept) * 100}%` }} />
                  </div>
                </td>
                <td className="num">{money(row.saving)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="row" style={{ alignItems: "flex-start" }}>
        <div className="panel" style={{ flex: 1 }}>
          <h2>By lever</h2>
          <table>
            <thead>
              <tr>
                <th>Lever</th>
                <th className="num">Count</th>
                <th className="num">Saving</th>
              </tr>
            </thead>
            <tbody>
              {d.by_lever.map((row) => (
                <tr key={row.lever}>
                  <td>
                    <span className="badge lever">{LEVER_LABELS[row.lever] ?? row.lever}</span>
                  </td>
                  <td className="num">{row.count}</td>
                  <td className="num">{money(row.saving)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="panel" style={{ flex: 1 }}>
          <h2>Recommendation status</h2>
          <table>
            <thead>
              <tr>
                <th>Status</th>
                <th className="num">Count</th>
              </tr>
            </thead>
            <tbody>
              {d.by_status.map((row) => (
                <tr key={row.status}>
                  <td>
                    <span className={`badge ${row.status}`}>
                      {STATUS_LABELS[row.status] ?? row.status}
                    </span>
                  </td>
                  <td className="num">{row.count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
