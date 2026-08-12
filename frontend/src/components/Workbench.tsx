import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  Country,
  Department,
  Lever,
  Plan,
  ScenarioOverrides,
  TaxRegion,
  WhatIfOption,
  WhatIfResult,
} from "../api";
import {
  LEVER_LABELS,
  MEASURE_LABELS,
  STATUS_LABELS,
  TAX_LABELS,
  money,
  pct,
  rate,
  signedMoney,
  unitMoney,
} from "../format";
import { Cited } from "./Provenance";
import { useCosting } from "../costing";
import { useTheme } from "../theme";

/**
 * The what-if workbench.
 *
 * Every keystroke recomputes the whole option set server-side. That is
 * affordable because the recomputation is pure rules-engine arithmetic — no
 * model call, no writes — and it is *necessary* because the alternative is
 * approximating in the browser, which is how a demo figure and a filed figure
 * end up disagreeing.
 */

/* ------------------------------------------------------------------ */
/* Chart                                                               */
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
  const { resolved } = useTheme();
  const W = 460;
  const ROW = 34;
  const LABEL_W = 158;
  const max = Math.max(1, ...items.map((i) => Math.abs(i.value)));
  const muted = resolved === "dark" ? "#86868b" : "#6e6e73";
  const ink = resolved === "dark" ? "#f5f5f7" : "#1d1d1f";
  const accent = resolved === "dark" ? "#2997ff" : "#0071e3";
  const green = resolved === "dark" ? "#4ade80" : "#087443";

  return (
    <div className="chart">
      <h3>{title}</h3>
      <svg width="100%" viewBox={`0 0 ${W} ${Math.max(1, items.length) * ROW}`}>
        {items.map((it, i) => {
          const w = Math.max(2, (Math.abs(it.value) / max) * (W - LABEL_W - 92));
          const fill = it.baseline ? muted : it.selected ? green : accent;
          return (
            <g key={i} transform={`translate(0, ${i * ROW})`}>
              <text x={LABEL_W - 8} y={ROW / 2 + 4} textAnchor="end" fontSize={11} fill={muted}>
                {it.label.length > 26 ? `${it.label.slice(0, 25)}…` : it.label}
              </text>
              <rect
                className="bar-rect"
                x={LABEL_W}
                y={7}
                width={w}
                height={ROW - 14}
                rx={5}
                fill={fill}
                opacity={it.baseline ? 0.5 : 0.92}
              />
              <text
                x={LABEL_W + w + 7}
                y={ROW / 2 + 4}
                fontSize={11}
                fontWeight={600}
                fill={ink}
              >
                {fmt(it.value)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function Num({
  label,
  value,
  step,
  min,
  max,
  onChange,
}: {
  label: string;
  value: number | null | undefined;
  step?: string;
  min?: number;
  max?: number;
  onChange: (v: number | null) => void;
}) {
  return (
    <label className="field">
      {label}
      <input
        type="number"
        step={step ?? "0.01"}
        min={min}
        max={max}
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
  const { asOf } = useCosting();
  const [countries, setCountries] = useState<Country[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [regions, setRegions] = useState<TaxRegion[]>([]);
  const [leverCatalog, setLeverCatalog] = useState<Lever[]>([]);
  const [overrides, setOverrides] = useState<ScenarioOverrides>({});
  const [share, setShare] = useState(0.5);
  const [levers, setLevers] = useState<string[] | null>(null);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const timer = useRef<number>();

  // Initialize the form from the stored product.
  useEffect(() => {
    setPlan(null);
    setSelected(null);
    setResult(null);
    setOverrides({});
    api.countries().then(setCountries).catch(() => {});
    api.departments().then(setDepartments).catch(() => {});
    api
      .product(productId, asOf)
      .then((p) => {
        setOverrides({
          declared_value: p.declared_value,
          sell_price: p.sell_price,
          freight_per_unit: p.freight_per_unit,
          unit_count: p.unit_count,
          origin_iso: p.origin_iso,
          dest_iso: p.dest_iso,
          province_code: p.province_code,
          department_id: p.department_id ?? null,
          reexport_share: 0,
          deferral_days: 0,
        });
        const jur = p.dest_iso ?? undefined;
        api.levers(jur).then(setLeverCatalog).catch(() => {});
        api.taxes(jur, asOf).then((t) => setRegions(t.regions)).catch(() => {});
      })
      .catch((e) => setErr(String(e)));
  }, [productId, asOf]);

  // Debounced live recomputation on any constraint change.
  const recompute = useCallback(() => {
    if (!Object.keys(overrides).length) return;
    setBusy(true);
    api
      .whatIf(productId, overrides, share, levers, asOf)
      .then((r) => {
        setResult(r);
        setErr(null);
      })
      .catch((e) => setErr(String(e instanceof Error ? e.message : e)))
      .finally(() => setBusy(false));
  }, [productId, overrides, share, levers, asOf]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(recompute, 280);
    return () => window.clearTimeout(timer.current);
  }, [recompute]);

  const set = (patch: Partial<ScenarioOverrides>) => setOverrides((o) => ({ ...o, ...patch }));

  const key = (o: WhatIfOption) => `${o.lever}|${o.to_hs}|${o.to_treatment}`;
  const chosen = result?.options.find((o) => key(o) === selected) ?? null;
  const base = result?.baseline ?? null;
  const hasPrice = base?.margin != null;
  const ccy = result?.currency ?? "CAD";
  const autoLevers = useMemo(
    () => leverCatalog.filter((l) => l.auto && l.available),
    [leverCatalog],
  );

  const marginItems = useMemo(() => {
    if (!result || !base) return [];
    if (hasPrice) {
      return [
        { label: "Current (baseline)", value: Number(base.margin), baseline: true },
        ...result.options.map((o) => ({
          label: `${LEVER_LABELS[o.lever] ?? o.lever} → ${o.to_hs ?? o.to_treatment}`,
          value: Number(o.margin_after),
          selected: key(o) === selected,
        })),
      ];
    }
    return [
      { label: "Current duty", value: Number(base.duty), baseline: true },
      ...result.options.map((o) => ({
        label: `${LEVER_LABELS[o.lever] ?? o.lever} → ${o.to_hs ?? o.to_treatment}`,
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
        label: `${LEVER_LABELS[o.lever] ?? o.lever} → ${o.to_hs ?? o.to_treatment}`,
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
      const r = await api.finalize(
        productId,
        overrides,
        share,
        chosen.lever,
        chosen.to_hs,
        chosen.to_treatment,
        asOf,
      );
      setPlan(r.plan);
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setFinalizing(false);
    }
  }

  if (!result) {
    return err ? (
      <div className="error">{err}</div>
    ) : (
      <div className="panel">
        <div className="skeleton" style={{ height: 24, width: 240 }} />
        <div className="skeleton" style={{ height: 120, marginTop: 16 }} />
      </div>
    );
  }

  const p = result.product;
  const bd = base?.duty_breakdown;

  return (
    <>
      <div className="panel">
        <div className="row">
          <div>
            <h2>
              {p.sku ?? `#${p.id}`}{" "}
              <span className="muted" style={{ fontWeight: 400, fontSize: 14 }}>
                {result.jurisdiction?.authority} {result.jurisdiction?.tariff_name}
              </span>
            </h2>
            <p className="hint" style={{ margin: "4px 0 0" }}>
              {p.description?.slice(0, 110)}
            </p>
          </div>
          <div className="spacer" />
          {busy && <span className="chip">recomputing…</span>}
        </div>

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
          {regions.length > 0 && (
            <label className="field">
              Release province
              <select
                value={overrides.province_code ?? ""}
                onChange={(e) => set({ province_code: e.target.value || null })}
              >
                <option value="">—</option>
                {regions.map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.name}
                  </option>
                ))}
              </select>
            </label>
          )}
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
          <Num
            label={`Value for duty / unit (${ccy})`}
            value={overrides.declared_value}
            onChange={(v) => set({ declared_value: v })}
          />
          <Num
            label={`Sell price / unit (${ccy})`}
            value={overrides.sell_price}
            onChange={(v) => set({ sell_price: v })}
          />
          <Num
            label={`Freight / unit (${ccy})`}
            value={overrides.freight_per_unit}
            onChange={(v) => set({ freight_per_unit: v })}
          />
          <Num
            label="Units"
            value={overrides.unit_count}
            step="1"
            onChange={(v) => set({ unit_count: v })}
          />
          <Num
            label="Re-exported share (%)"
            value={
              overrides.reexport_share == null ? null : Math.round(overrides.reexport_share * 100)
            }
            step="1"
            min={0}
            max={100}
            onChange={(v) => set({ reexport_share: v == null ? 0 : v / 100 })}
          />
          <Num
            label="Duty deferral (days)"
            value={overrides.deferral_days}
            step="1"
            min={0}
            onChange={(v) => set({ deferral_days: v ?? 0 })}
          />
          <label className="field" style={{ minWidth: 200 }}>
            Saving to customer <b>{Math.round(share * 100)}%</b> · company{" "}
            <b>{Math.round((1 - share) * 100)}%</b>
            <input
              type="range"
              min={0}
              max={100}
              value={Math.round(share * 100)}
              onChange={(e) => setShare(Number(e.target.value) / 100)}
            />
          </label>
        </div>

        {autoLevers.length > 0 && (
          <div className="row" style={{ marginTop: 14 }}>
            <span className="muted" style={{ fontSize: 12 }}>
              Levers:
            </span>
            {autoLevers.map((l) => {
              const on = levers === null || levers.includes(l.key);
              return (
                <label className="inline" key={l.key} title={l.description}>
                  <input
                    type="checkbox"
                    checked={on}
                    onChange={(e) => {
                      const current = levers ?? autoLevers.map((x) => x.key);
                      setLevers(
                        e.target.checked
                          ? [...current, l.key]
                          : current.filter((x) => x !== l.key),
                      );
                    }}
                  />
                  {l.label}
                  {l.always_review && (
                    <span className="cite" title="Programme levers always route to a broker.">
                      ⚑
                    </span>
                  )}
                </label>
              );
            })}
          </div>
        )}

        {result.coverage?.unpriced_items?.length > 0 && (
          <div className="notice" style={{ marginTop: 14 }}>
            {result.coverage.unpriced_items.length} candidate item(s) have no rate on file for{" "}
            {result.scenario.as_of} ({result.coverage.unpriced_items.join(", ")}). Options for
            them are hidden — that is missing rate history, not an absence of the rule.
          </div>
        )}

        {base && bd && (
          <div className="strip">
            <div className="item">
              <span className="k">Current item</span>
              <span className="v mono">{base.hs_code}</span>
            </div>
            <div className="item">
              <span className="k">Column</span>
              <span className="v">
                <span className="badge treatment">{base.treatment}</span>{" "}
                <span className="muted" style={{ fontSize: 12 }}>
                  {rate(bd.ad_valorem)}
                </span>
              </span>
            </div>
            <div className="item">
              <span className="k">Duty</span>
              <span className="v">
                {money(base.duty, ccy)}
                {bd.measures_duty > 0 && (
                  <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>
                    {" "}
                    ({money(bd.schedule_duty, ccy)} + {money(bd.measures_duty, ccy)} measures)
                  </span>
                )}
              </span>
            </div>
            <div className="item">
              <span className="k">Landed</span>
              <span className="v">{money(base.landed, ccy)}</span>
            </div>
            {hasPrice && (
              <>
                <div className="item">
                  <span className="k">Revenue</span>
                  <span className="v">{money(base.revenue, ccy)}</span>
                </div>
                <div className="item">
                  <span className="k">Margin</span>
                  <span
                    className="v"
                    style={{ color: Number(base.margin) < 0 ? "var(--red)" : undefined }}
                  >
                    {money(base.margin, ccy)}{" "}
                    <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>
                      ({pct(base.margin_pct)})
                    </span>
                  </span>
                </div>
              </>
            )}
            <div className="item">
              <span className="k" title="Paid at release, reclaimed as an input tax credit.">
                Tax float
              </span>
              <span className="v">{money(base.tax_float, ccy)}</span>
            </div>
          </div>
        )}

        {bd && bd.charges.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <p className="hint" style={{ marginBottom: 8 }}>
              Additional measures stacking on the schedule rate. A preferential column replaces
              the rate but not these.
            </p>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Measure</th>
                    <th>Authority</th>
                    <th className="num">Rate</th>
                    <th className="num">Amount</th>
                    <th>Remission</th>
                  </tr>
                </thead>
                <tbody>
                  {bd.charges.map((c) => (
                    <tr key={`${c.kind}-${c.authority_ref}-${c.name}`}>
                      <td>
                        <span className="badge measure">
                          {MEASURE_LABELS[c.kind] ?? c.kind}
                        </span>{" "}
                        <span style={{ fontSize: 12 }}>{c.name.slice(0, 70)}</span>
                      </td>
                      <td className="cite">{c.authority_ref ?? "—"}</td>
                      <td className="num">{rate(c.ad_valorem)}</td>
                      <td className="num">{money(c.amount, ccy)}</td>
                      <td className="cite">
                        {c.remission_available ? "framework exists" : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {base && base.taxes.charges.length > 0 && (
          <div className="row" style={{ marginTop: 12 }}>
            {base.taxes.charges.map((c) => (
              <span
                key={`${c.region_code}-${c.kind}`}
                className="chip"
                title={c.note ?? undefined}
              >
                {TAX_LABELS[c.kind] ?? c.kind} {rate(c.rate)} <b>{money(c.amount, ccy)}</b>
                {c.recoverable ? " · recoverable" : " · a real cost"}
              </span>
            ))}
          </div>
        )}
      </div>

      {result.options.length > 0 && (
        <div className="row" style={{ alignItems: "stretch", gap: 18 }}>
          <div className="panel" style={{ flex: 1, minWidth: 320, marginTop: 20 }}>
            <BarChart
              title={hasPrice ? "Company margin by option" : "Duty by option"}
              items={marginItems}
              fmt={(v) => money(v, ccy)}
            />
          </div>
          {hasPrice && (
            <div className="panel" style={{ flex: 1, minWidth: 320, marginTop: 20 }}>
              <BarChart
                title="Customer price per unit by option"
                items={priceItems}
                fmt={(v) => unitMoney(v, ccy)}
              />
            </div>
          )}
        </div>
      )}

      <div className="panel">
        <h2>Options under this scenario</h2>
        {result.options.length === 0 && (
          <p className="empty">
            No saving under the current constraints. Try another origin, assert a re-export
            share to open the relief programmes, or enable more levers.
          </p>
        )}
        {result.options.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th />
                  <th>Lever</th>
                  <th>Change</th>
                  <th className="num">Duty now</th>
                  <th className="num">Duty after</th>
                  <th className="num">Saving</th>
                  <th className="num">Price/unit</th>
                  <th className="num">Company Δ</th>
                  {hasPrice && <th className="num">Margin after</th>}
                  <th className="num">Conf.</th>
                  <th>Gate</th>
                </tr>
              </thead>
              <tbody>
                {result.options.map((o) => (
                  <tr
                    key={key(o)}
                    className={`clickable${selected === key(o) ? " selected-row" : ""}`}
                    onClick={() => setSelected(key(o))}
                  >
                    <td>
                      <input type="radio" checked={selected === key(o)} readOnly />
                    </td>
                    <td>
                      <span className="badge lever">{LEVER_LABELS[o.lever] ?? o.lever}</span>
                      {o.agreement && <div className="cite">{o.agreement}</div>}
                    </td>
                    <td className="graph-path">
                      {o.to_hs && o.to_hs !== o.from_hs ? `${o.from_hs} → ${o.to_hs}` : o.from_hs}
                      {o.to_treatment !== o.from_treatment && (
                        <div style={{ marginTop: 3 }}>
                          <span className="badge treatment">
                            {o.from_treatment} → {o.to_treatment}
                          </span>
                        </div>
                      )}
                      {o.citation_id && <div className="cite">Cite: {o.citation_id}</div>}
                    </td>
                    <td className="num">{money(o.current_duty, ccy)}</td>
                    <td className="num">{money(o.proposed_duty, ccy)}</td>
                    <td className="num pos" style={{ fontWeight: 600 }}>
                      <Cited sources={o.provenance}>{money(o.saving, ccy)}</Cited>
                    </td>
                    <td className="num">
                      {o.unit_price_after != null ? (
                        <>
                          {unitMoney(o.unit_price_after, ccy)}
                          <div className="cite">{unitMoney(o.unit_price_delta, ccy)}/unit</div>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="num pos">{signedMoney(o.company_benefit, ccy)}</td>
                    {hasPrice && (
                      <td className="num">
                        {money(o.margin_after, ccy)}{" "}
                        <span className="cite">({pct(o.margin_pct_after)})</span>
                      </td>
                    )}
                    <td className="num">{pct(o.confidence, 0)}</td>
                    <td>
                      <span className={`badge ${o.status}`}>
                        {STATUS_LABELS[o.status] ?? o.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {chosen && (
          <div style={{ marginTop: 16 }}>
            <p className="rationale">{chosen.rationale}</p>
            {chosen.tax_float_delta != null && chosen.tax_float_delta !== 0 && (
              <p className="cite">
                GST/HST float changes by {signedMoney(chosen.tax_float_delta, ccy)} — working
                capital, not margin.
              </p>
            )}
          </div>
        )}

        <div className="row" style={{ marginTop: 18 }}>
          <button className="btn ok" disabled={!chosen || finalizing} onClick={doFinalize}>
            {finalizing ? "Finalizing…" : "Finalize selected option"}
          </button>
          {!chosen && <span className="muted">Select an option row to finalize.</span>}
        </div>
        {err && (
          <div className="error" style={{ marginTop: 12 }}>
            {err}
          </div>
        )}

        {plan && (
          <div className="finalized-box">
            <b>Plan #{plan.id} finalized.</b> Saving {money(plan.saving, plan.currency)} — the
            customer keeps {money(plan.customer_benefit, plan.currency)}, the company keeps{" "}
            {money(plan.company_benefit, plan.currency)}. Costed against the rules in force on{" "}
            {plan.as_of}.
            <div className="row" style={{ marginTop: 12 }}>
              <a className="btn" href={`/api/plans/${plan.id}/export`}>
                Download XLSX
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
