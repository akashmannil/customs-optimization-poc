import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  Country,
  Department,
  Plan,
  ScenarioOverrides,
  WhatIfOption,
  WhatIfResult,
} from "../api";
import { LEVER_LABELS, STATUS_LABELS, money, pct, unitMoney } from "../format";

const ALL_LEVERS = ["hs_reclassification", "fta_origin_qualification"];

/* ------------------------------------------------------------------ */
/* Simple horizontal bar chart (pure SVG, no deps)                     */
/* ------------------------------------------------------------------ */
function BarChart({
  title,
  items,
  fmt,
}: {
  title: string;
  items: { label: string; value: number; baseline?: boolean; selected?: boolean }[];
  fmt: (v: number) => string;
}) {
  const W = 460;
  const ROW = 34;
  const LABEL_W = 150;
  const max = Math.max(1, ...items.map((i) => Math.abs(i.value)));
  return (
    <div className="chart">
      <h3>{title}</h3>
      <svg width="100%" viewBox={`0 0 ${W} ${items.length * ROW}`}>
        {items.map((it, i) => {
          const w = Math.max(2, (Math.abs(it.value) / max) * (W - LABEL_W - 90));
          const y = i * ROW;
          const fill = it.baseline ? "#94a3b8" : it.selected ? "#047857" : "#4f46e5";
          return (
            <g key={i} transform={`translate(0, ${y})`}>
              <text x={LABEL_W - 8} y={ROW / 2 + 4} textAnchor="end" fontSize={11} fill="#334155">
                {it.label.length > 24 ? it.label.slice(0, 23) + "…" : it.label}
              </text>
              <rect x={LABEL_W} y={7} width={w} height={ROW - 14} rx={4} fill={fill} opacity={0.9} />
              <text x={LABEL_W + w + 6} y={ROW / 2 + 4} fontSize={11} fontWeight={600} fill="#0f172a">
                {fmt(it.value)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Constraint inputs                                                   */
/* ------------------------------------------------------------------ */
function Num({
  label,
  value,
  step,
  onChange,
}: {
  label: string;
  value: number | null | undefined;
  step?: string;
  onChange: (v: number | null) => void;
}) {
  return (
    <label className="field">
      {label}
      <input
        type="number"
        step={step ?? "0.01"}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
      />
    </label>
  );
}

/* ------------------------------------------------------------------ */
/* The workbench                                                       */
/* ------------------------------------------------------------------ */
export function Workbench({ productId }: { productId: number }) {
  const [countries, setCountries] = useState<Country[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [overrides, setOverrides] = useState<ScenarioOverrides>({});
  const [share, setShare] = useState(0.5);
  const [levers, setLevers] = useState<string[]>(ALL_LEVERS);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [selected, setSelected] = useState<string | null>(null); // `${lever}|${to_hs}`
  const [busy, setBusy] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const timer = useRef<number>();

  // Initialize the form from the stored product.
  useEffect(() => {
    setPlan(null);
    setSelected(null);
    setOverrides({});
    api.countries().then(setCountries).catch(() => {});
    api.departments().then(setDepartments).catch(() => {});
    api
      .product(productId)
      .then((p) =>
        setOverrides({
          declared_value: p.declared_value,
          sell_price: p.sell_price,
          freight_per_unit: p.freight_per_unit,
          unit_count: p.unit_count,
          origin_iso: p.origin_iso,
          department_id: p.department_id ?? null,
        }),
      )
      .catch((e) => setErr(String(e)));
  }, [productId]);

  // Debounced live recomputation on any constraint change.
  const recompute = useCallback(() => {
    setBusy(true);
    api
      .whatIf(productId, overrides, share, levers)
      .then((r) => {
        setResult(r);
        setErr(null);
      })
      .catch((e) => setErr(String(e)))
      .finally(() => setBusy(false));
  }, [productId, overrides, share, levers]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(recompute, 300);
    return () => window.clearTimeout(timer.current);
  }, [recompute]);

  const set = (patch: Partial<ScenarioOverrides>) =>
    setOverrides((o) => ({ ...o, ...patch }));

  const key = (o: WhatIfOption) => `${o.lever}|${o.to_hs}`;
  const chosen = result?.options.find((o) => key(o) === selected) ?? null;
  const base = result?.baseline ?? null;
  const hasPrice = base?.margin != null;

  const marginItems = useMemo(() => {
    if (!result || !base) return [];
    if (hasPrice) {
      return [
        { label: "Current (baseline)", value: Number(base.margin), baseline: true },
        ...result.options.map((o) => ({
          label: `${LEVER_LABELS[o.lever] ?? o.lever} → ${o.to_hs}`,
          value: Number(o.margin_after),
          selected: key(o) === selected,
        })),
      ];
    }
    return [
      { label: "Current duty", value: Number(base.duty), baseline: true },
      ...result.options.map((o) => ({
        label: `${LEVER_LABELS[o.lever] ?? o.lever} → ${o.to_hs}`,
        value: Number(o.proposed_duty),
        selected: key(o) === selected,
      })),
    ];
  }, [result, base, hasPrice, selected]);

  const priceItems = useMemo(() => {
    if (!result || !base || !hasPrice) return [];
    return [
      { label: "Current price/unit", value: Number(base.unit_price), baseline: true },
      ...result.options.map((o) => ({
        label: `${LEVER_LABELS[o.lever] ?? o.lever} → ${o.to_hs}`,
        value: Number(o.unit_price_after),
        selected: key(o) === selected,
      })),
    ];
  }, [result, base, hasPrice, selected]);

  async function doFinalize() {
    if (!chosen) return;
    setFinalizing(true);
    setErr(null);
    try {
      const r = await api.finalize(productId, overrides, share, chosen.lever, chosen.to_hs);
      setPlan(r.plan);
    } catch (e) {
      setErr(String(e));
    } finally {
      setFinalizing(false);
    }
  }

  if (!result)
    return err ? <div className="error">{err}</div> : <p className="muted">Loading workbench…</p>;

  const p = result.product;

  return (
    <>
      <div className="panel">
        <div className="row">
          <h2 style={{ margin: 0 }}>
            Optimizer — {p.sku ?? `#${p.id}`}
          </h2>
          <span className="muted">{p.description?.slice(0, 90)}</span>
          <div className="spacer" />
          {busy && <span className="muted">recomputing…</span>}
        </div>

        {/* ---- constraints ---- */}
        <div className="constraints">
          <label className="field">
            Origin country
            <select
              value={overrides.origin_iso ?? ""}
              onChange={(e) => set({ origin_iso: e.target.value || null })}
            >
              {countries.map((c) => (
                <option key={c.iso} value={c.iso}>
                  {c.name} ({c.iso})
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Department
            <select
              value={overrides.department_id ?? ""}
              onChange={(e) =>
                set({ department_id: e.target.value === "" ? null : Number(e.target.value) })
              }
            >
              <option value="">Unassigned</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          <Num label="Declared value / unit" value={overrides.declared_value} onChange={(v) => set({ declared_value: v })} />
          <Num label="Sell price / unit" value={overrides.sell_price} onChange={(v) => set({ sell_price: v })} />
          <Num label="Freight / unit" value={overrides.freight_per_unit} onChange={(v) => set({ freight_per_unit: v })} />
          <Num label="Units" value={overrides.unit_count} step="1" onChange={(v) => set({ unit_count: v })} />
          <label className="field" style={{ minWidth: 220 }}>
            Savings to customer: <b>{Math.round(share * 100)}%</b> · company:{" "}
            <b>{Math.round((1 - share) * 100)}%</b>
            <input
              type="range"
              min={0}
              max={100}
              value={Math.round(share * 100)}
              onChange={(e) => setShare(Number(e.target.value) / 100)}
            />
          </label>
          <label className="field">
            Levers
            <span className="row" style={{ gap: 12 }}>
              {ALL_LEVERS.map((l) => (
                <label key={l} style={{ fontSize: 12, display: "inline-flex", gap: 4 }}>
                  <input
                    type="checkbox"
                    checked={levers.includes(l)}
                    onChange={(e) =>
                      setLevers((cur) =>
                        e.target.checked ? [...cur, l] : cur.filter((x) => x !== l),
                      )
                    }
                  />
                  {LEVER_LABELS[l]}
                </label>
              ))}
            </span>
          </label>
        </div>

        {/* ---- baseline strip ---- */}
        {base && (
          <div className="baseline-strip">
            <span>
              Current: <b>{base.hs_code}</b>
              {base.remedies.length > 0 && (
                <span className="muted"> (+ {base.remedies.join(", ")})</span>
              )}
            </span>
            <span>Duty <b>{money(base.duty)}</b></span>
            <span>Landed <b>{money(base.landed)}</b></span>
            {hasPrice && (
              <>
                <span>Revenue <b>{money(base.revenue)}</b></span>
                <span>
                  Margin <b>{money(base.margin)}</b>{" "}
                  <span className="muted">({pct(base.margin_pct)})</span>
                </span>
              </>
            )}
            {!hasPrice && (
              <span className="muted">Set a sell price to see margin economics.</span>
            )}
          </div>
        )}
      </div>

      {/* ---- charts ---- */}
      {result.options.length > 0 && (
        <div className="row" style={{ alignItems: "stretch" }}>
          <div className="panel" style={{ flex: 1 }}>
            <BarChart
              title={hasPrice ? "Company margin by option (total)" : "Duty by option (total)"}
              items={marginItems}
              fmt={(v) => money(v)}
            />
          </div>
          {hasPrice && (
            <div className="panel" style={{ flex: 1 }}>
              <BarChart
                title="Customer price per unit by option"
                items={priceItems}
                fmt={(v) => unitMoney(v)}
              />
            </div>
          )}
        </div>
      )}

      {/* ---- option rows ---- */}
      <div className="panel">
        <h2>Options under this scenario</h2>
        {result.options.length === 0 && (
          <p className="muted">
            No saving opportunities under the current constraints — try another origin or
            enable more levers.
          </p>
        )}
        {result.options.length > 0 && (
          <table>
            <thead>
              <tr>
                <th></th>
                <th>Lever</th>
                <th>Change</th>
                <th className="num">Duty now</th>
                <th className="num">Duty after</th>
                <th className="num">Saving</th>
                <th className="num">Customer price/unit</th>
                <th className="num">Company margin Δ</th>
                {hasPrice && <th className="num">Margin after</th>}
                <th className="num">Conf.</th>
                <th>Gate</th>
              </tr>
            </thead>
            <tbody>
              {result.options.map((o) => (
                <tr
                  key={key(o)}
                  onClick={() => setSelected(key(o))}
                  style={{ cursor: "pointer" }}
                  className={selected === key(o) ? "selected-row" : ""}
                >
                  <td>
                    <input type="radio" checked={selected === key(o)} readOnly />
                  </td>
                  <td>
                    <span className="badge lever">{LEVER_LABELS[o.lever] ?? o.lever}</span>
                    {o.agreement && <div className="cite">{o.agreement}</div>}
                  </td>
                  <td className="graph-path">
                    {o.from_hs}
                    {o.to_hs && o.to_hs !== o.from_hs ? ` → ${o.to_hs}` : ""}
                    {o.citation_id && <div className="cite">Cite: {o.citation_id}</div>}
                  </td>
                  <td className="num">{money(o.current_duty)}</td>
                  <td className="num">{money(o.proposed_duty)}</td>
                  <td className="num" style={{ color: "var(--green)", fontWeight: 650 }}>
                    {money(o.saving)}
                  </td>
                  <td className="num">
                    {o.unit_price_after != null ? (
                      <>
                        {unitMoney(o.unit_price_after)}
                        <div className="cite">{unitMoney(o.unit_price_delta)}/unit</div>
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="num" style={{ color: "var(--green)" }}>
                    +{money(o.company_benefit)}
                  </td>
                  {hasPrice && (
                    <td className="num">
                      {money(o.margin_after)}{" "}
                      <span className="cite">({pct(o.margin_pct_after)})</span>
                    </td>
                  )}
                  <td className="num">{pct(o.confidence)}</td>
                  <td>
                    <span className={`badge ${o.status}`}>
                      {STATUS_LABELS[o.status] ?? o.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {chosen?.rationale && (
          <p className="hint" style={{ marginTop: 10 }}>
            Basis: {chosen.rationale}
          </p>
        )}

        {/* ---- finalize ---- */}
        <div className="row" style={{ marginTop: 14 }}>
          <button className="btn ok" disabled={!chosen || finalizing} onClick={doFinalize}>
            {finalizing ? "Finalizing…" : "Finalize selected option"}
          </button>
          {!chosen && <span className="muted">Select an option row to finalize.</span>}
          {err && <span className="error">{err}</span>}
        </div>

        {plan && (
          <div className="finalized-box">
            <b>Plan #{plan.id} finalized.</b> Saving {money(plan.saving)} — customer keeps{" "}
            {money(plan.customer_benefit)}, company keeps {money(plan.company_benefit)}.
            <div className="row" style={{ marginTop: 8 }}>
              <a className="btn" href={`/api/plans/${plan.id}/export`}>
                Download XLSX report
              </a>
              <a className="btn ghost" href={`/api/plans/${plan.id}/export.json`}>
                JSON
              </a>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
