import { useEffect, useState } from "react";
import { api, Dashboard as DashboardData } from "../api";
import { LEVER_LABELS, STATUS_LABELS, day, money, num } from "../format";
import { useCosting } from "../costing";

export function Dashboard() {
  const { asOf } = useCosting();
  const [d, setD] = useState<DashboardData | null>(null);
  const [currency, setCurrency] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setD(null);
    api
      .dashboard(asOf, currency ?? undefined)
      .then((data) => {
        setD(data);
        if (!currency) setCurrency(data.currency);
      })
      .catch((e) => setErr(String(e)));
  }, [asOf, currency]);

  if (err) return <div className="error">{err}</div>;
  if (!d) {
    return (
      <>
        <div className="cards">
          {[0, 1, 2, 3].map((i) => (
            <div className="card" key={i}>
              <div className="skeleton" style={{ width: 110 }} />
              <div className="skeleton" style={{ height: 30, marginTop: 12 }} />
            </div>
          ))}
        </div>
        <div className="panel">
          <div className="skeleton" style={{ height: 180 }} />
        </div>
      </>
    );
  }

  const ccy = currency ?? d.currency;
  const t = d.by_currency[ccy] ?? d.totals;
  const depts = d.by_department.filter((r) => r.currency === ccy);
  const levers = d.by_lever.filter((r) => r.currency === ccy);
  const maxDept = Math.max(1, ...depts.map((x) => Number(x.saving)));

  return (
    <>
      <div className="row" style={{ marginBottom: 18 }}>
        <p className="hint" style={{ margin: 0 }}>
          Costed against the rules in force on <b>{day(d.as_of)}</b>. Figures are reported per
          currency — adding CAD to USD would be a number that means nothing.
        </p>
        <div className="spacer" />
        {d.currencies.length > 1 && (
          <span className="segmented">
            {d.currencies.map((c) => (
              <button key={c} aria-pressed={ccy === c} onClick={() => setCurrency(c)}>
                {c}
              </button>
            ))}
          </span>
        )}
      </div>

      <div className="cards stagger">
        <div className="card">
          <div className="k">Duty payable</div>
          <div className="v">{money(t.current_duty_total, ccy)}</div>
          <div className="foot">
            incl. surtax and SIMA, across {num(t.products)} classified line(s)
          </div>
        </div>
        <div className="card">
          <div className="k">Identified savings</div>
          <div className="v green">{money(t.total_potential_saving, ccy)}</div>
          <div className="foot">{num(t.products_with_opportunity)} lines with an option</div>
        </div>
        <div className="card">
          <div className="k">Cleared the gate</div>
          <div className="v green">{money(t.captured_saving, ccy)}</div>
          <div className="foot">auto-approved or broker-approved</div>
        </div>
        <div className="card">
          <div className="k">Awaiting a broker</div>
          <div className="v amber">{money(t.pending_saving, ccy)}</div>
          <div className="foot">below the confidence threshold, or programme-gated</div>
        </div>
      </div>

      <div className="cards stagger" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="k">Portfolio revenue</div>
          <div className="v">{money(t.portfolio_revenue, ccy)}</div>
          <div className="foot">{num(t.priced_products)} priced lines</div>
        </div>
        <div className="card">
          <div className="k">Margin now</div>
          <div className="v">{money(t.portfolio_margin, ccy)}</div>
          <div className="foot">after duty and non-recoverable tax</div>
        </div>
        <div className="card">
          <div className="k">Margin ceiling</div>
          <div className="v green">{money(t.portfolio_margin_after_potential, ccy)}</div>
          <div className="foot">if every saving were kept in full — tune the split per line</div>
        </div>
        <div className="card">
          <div className="k">Recoverable tax float</div>
          <div className="v">{money(t.recoverable_tax_total, ccy)}</div>
          <div className="foot">
            GST/HST paid at release and reclaimed later — working capital, not margin
          </div>
        </div>
      </div>

      <div className="panel">
        <h2>Where the savings sit</h2>
        <p className="hint">
          Each line contributes only its single best option, so overlapping levers are never
          double-counted.
        </p>
        {depts.length === 0 ? (
          <p className="empty">No opportunities found in {ccy}.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Department</th>
                  <th className="num">Lines</th>
                  <th style={{ width: "45%" }}>Potential saving</th>
                  <th className="num">Amount</th>
                </tr>
              </thead>
              <tbody>
                {depts.map((row) => (
                  <tr key={row.department}>
                    <td>{row.department}</td>
                    <td className="num">{row.products}</td>
                    <td>
                      <div className="bar green">
                        <span style={{ width: `${(Number(row.saving) / maxDept) * 100}%` }} />
                      </div>
                    </td>
                    <td className="num">{money(row.saving, ccy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="row" style={{ alignItems: "flex-start", gap: 18 }}>
        <div className="panel" style={{ flex: 1, minWidth: 300 }}>
          <h2>By lever</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Lever</th>
                  <th className="num">Count</th>
                  <th className="num">Saving</th>
                </tr>
              </thead>
              <tbody>
                {levers.map((row) => (
                  <tr key={row.lever}>
                    <td>
                      <span className="badge lever">{LEVER_LABELS[row.lever] ?? row.lever}</span>
                    </td>
                    <td className="num">{row.count}</td>
                    <td className="num">{money(row.saving, ccy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="panel" style={{ flex: 1, minWidth: 300 }}>
          <h2>Book &amp; gate</h2>
          <div className="table-wrap">
            <table>
              <tbody>
                {d.by_jurisdiction.map((j) => (
                  <tr key={j.jurisdiction}>
                    <td>
                      <span className="badge treatment">{j.jurisdiction}</span> {j.name}
                    </td>
                    <td className="num">
                      {j.products} line(s) · {j.currency}
                    </td>
                  </tr>
                ))}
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
      </div>

      <div className="panel">
        <h2>Rules in force</h2>
        <p className="hint">
          Which editions produced the figures above. Change the as-of date in the header to cost
          against a different one.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Version</th>
                <th>Title</th>
                <th>Jurisdiction</th>
                <th>In force from</th>
              </tr>
            </thead>
            <tbody>
              {d.active_rule_versions.map((v) => (
                <tr key={v.label}>
                  <td className="mono">{v.label}</td>
                  <td>{v.title}</td>
                  <td>{v.jurisdiction_iso ?? "—"}</td>
                  <td>{day(v.effective_from)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
