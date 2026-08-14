import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  BatchImpact,
  GraphData,
  GraphNode,
  GraphSelection,
  LineOption,
  OptionLine,
  PortfolioOptions,
} from "../api";
import { LEVER_LABELS, money, pct, signedMoney } from "../format";
import { useCosting } from "../costing";

/**
 * Interactive knowledge graph.
 *
 * The graph is not a picture of the data — it is the control surface for it.
 * Clicking a tariff-item node toggles the option that moves goods onto it, and
 * the panel beside it re-costs the whole book through the same rules engine that
 * costs a single line. So "what if we reclassified everything that could move to
 * 8528.52?" is one click, and the answer is a real figure with real provenance,
 * not a client-side estimate.
 *
 * Layout is a small force simulation run to convergence once, then frozen —
 * a permanently jiggling graph is hostile to read and to click.
 */

const NODE_KINDS = [
  "Product",
  "HSCode",
  "Treatment",
  "Measure",
  "Ruling",
  "TradeAgreement",
  "Country",
  "Program",
  "Department",
  "Shipment",
  "Jurisdiction",
] as const;
type NodeKind = (typeof NODE_KINDS)[number];

const COLORS: Record<string, string> = {
  Product: "#0071e3",
  HSCode: "#0a84c1",
  Treatment: "#6a3fc4",
  Measure: "#c1121f",
  Ruling: "#a25c00",
  TradeAgreement: "#7c3aed",
  Country: "#087443",
  Program: "#0f766e",
  Department: "#c2185b",
  Shipment: "#5b6470",
  Jurisdiction: "#3f3f46",
};

const DEFAULT_KINDS: NodeKind[] = [
  "Product",
  "HSCode",
  "Treatment",
  "Measure",
  "Ruling",
  "Country",
];

interface Placed {
  id: number;
  x: number;
  y: number;
  vx: number;
  vy: number;
  node: GraphNode;
}

function nodeText(n: GraphNode): string {
  const p = n.properties as Record<string, unknown>;
  const raw = String(
    p.code ?? p.sku ?? p.iso ?? p.citation ?? p.ref ?? p.name ?? p.id ?? n.id,
  );
  return raw.length > 20 ? `${raw.slice(0, 19)}…` : raw;
}

const W = 1100;
const H = 640;

/** Deterministic force-directed layout, run once and frozen. */
function layout(nodes: GraphNode[], edges: { source: number; target: number }[]): Map<number, Placed> {
  const placed = new Map<number, Placed>();
  // Seed on a ring by label so runs are reproducible and clusters start apart.
  const byKind = new Map<string, GraphNode[]>();
  for (const n of nodes) {
    const list = byKind.get(n.label) ?? [];
    list.push(n);
    byKind.set(n.label, list);
  }
  const kinds = [...byKind.keys()];
  kinds.forEach((kind, ki) => {
    const list = byKind.get(kind)!;
    const angle = (ki / Math.max(1, kinds.length)) * Math.PI * 2;
    const cx = W / 2 + Math.cos(angle) * W * 0.3;
    const cy = H / 2 + Math.sin(angle) * H * 0.32;
    list.forEach((n, i) => {
      const a = (i / Math.max(1, list.length)) * Math.PI * 2;
      const r = 30 + Math.sqrt(list.length) * 12;
      placed.set(n.id, {
        id: n.id,
        x: cx + Math.cos(a) * r,
        y: cy + Math.sin(a) * r,
        vx: 0,
        vy: 0,
        node: n,
      });
    });
  });

  const links = edges.filter((e) => placed.has(e.source) && placed.has(e.target));
  const list = [...placed.values()];
  for (let step = 0; step < 260; step++) {
    const alpha = 1 - step / 260;
    // Repulsion — O(n^2) is fine at this scale and avoids a quadtree.
    for (let i = 0; i < list.length; i++) {
      for (let j = i + 1; j < list.length; j++) {
        const a = list[i];
        const b = list[j];
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 1) {
          dx = (i - j) * 0.5 || 0.5;
          dy = 0.5;
          d2 = 1;
        }
        const force = (5200 * alpha) / d2;
        const d = Math.sqrt(d2);
        a.vx += (dx / d) * force;
        a.vy += (dy / d) * force;
        b.vx -= (dx / d) * force;
        b.vy -= (dy / d) * force;
      }
    }
    // Springs
    for (const e of links) {
      const a = placed.get(e.source)!;
      const b = placed.get(e.target)!;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d = Math.hypot(dx, dy) || 1;
      const force = ((d - 130) * 0.045 * alpha) / d;
      a.vx += dx * force;
      a.vy += dy * force;
      b.vx -= dx * force;
      b.vy -= dy * force;
    }
    // Centre gravity + damping
    for (const n of list) {
      n.vx += (W / 2 - n.x) * 0.0016 * alpha;
      n.vy += (H / 2 - n.y) * 0.0016 * alpha;
      n.x += (n.vx *= 0.82);
      n.y += (n.vy *= 0.82);
      n.x = Math.max(70, Math.min(W - 70, n.x));
      n.y = Math.max(28, Math.min(H - 28, n.y));
    }
  }
  return placed;
}

const selectionKey = (s: GraphSelection) =>
  `${s.product_id}|${s.lever}|${s.to_hs ?? ""}|${s.to_treatment ?? ""}`;

export function GraphExplorer() {
  const { asOf, jurisdiction, currency } = useCosting();
  const [data, setData] = useState<GraphData | null>(null);
  const [options, setOptions] = useState<PortfolioOptions | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [kinds, setKinds] = useState<NodeKind[]>(DEFAULT_KINDS);
  const [focus, setFocus] = useState<number | null>(null);
  const [picked, setPicked] = useState<Map<string, GraphSelection>>(new Map());
  const [share, setShare] = useState(0.4);
  const [impact, setImpact] = useState<BatchImpact | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number>();

  useEffect(() => {
    setErr(null);
    setPicked(new Map());
    setImpact(null);
    Promise.all([api.graph(jurisdiction), api.graphOptions(asOf, jurisdiction)])
      .then(([g, o]) => {
        setData(g);
        setOptions(o);
      })
      .catch((e) => setErr(String(e)));
  }, [asOf, jurisdiction]);

  /** Index: which options move a product onto a given tariff item / treatment. */
  const optionIndex = useMemo(() => {
    const byHs = new Map<string, { line: OptionLine; option: LineOption }[]>();
    const byTreatment = new Map<string, { line: OptionLine; option: LineOption }[]>();
    for (const line of options?.lines ?? []) {
      for (const option of line.options) {
        if (option.lever === "hs_reclassification" && option.to_hs) {
          const list = byHs.get(option.to_hs) ?? [];
          list.push({ line, option });
          byHs.set(option.to_hs, list);
        }
        if (option.lever === "tariff_treatment_claim" && option.to_treatment) {
          const list = byTreatment.get(option.to_treatment) ?? [];
          list.push({ line, option });
          byTreatment.set(option.to_treatment, list);
        }
      }
    }
    return { byHs, byTreatment };
  }, [options]);

  const visible = useMemo(() => {
    if (!data) return null;
    const allowed = new Set<string>(kinds);
    const nodes = data.nodes.filter((n) => allowed.has(n.label));
    const ids = new Set(nodes.map((n) => n.id));
    const edges = data.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
    return { nodes, edges };
  }, [data, kinds]);

  const placed = useMemo(
    () => (visible ? layout(visible.nodes, visible.edges) : new Map<number, Placed>()),
    [visible],
  );

  /** Neighbours of the focused node — everything else dims. */
  const neighbourhood = useMemo(() => {
    if (focus == null || !visible) return null;
    const ids = new Set<number>([focus]);
    for (const e of visible.edges) {
      if (e.source === focus) ids.add(e.target);
      if (e.target === focus) ids.add(e.source);
    }
    return ids;
  }, [focus, visible]);

  // Recost whenever the selection or split changes, debounced so dragging the
  // slider doesn't fire a request per pixel.
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (picked.size === 0) {
      setImpact(null);
      return;
    }
    setBusy(true);
    timer.current = window.setTimeout(() => {
      api
        .graphImpact([...picked.values()], share, asOf)
        .then(setImpact)
        .catch((e) => setErr(String(e)))
        .finally(() => setBusy(false));
    }, 260);
    return () => window.clearTimeout(timer.current);
  }, [picked, share, asOf]);

  const toggleSelections = useCallback((batch: GraphSelection[]) => {
    setPicked((current) => {
      const next = new Map(current);
      // If every option in the batch is already on, the click turns them off.
      const allOn = batch.every((s) => next.has(selectionKey(s)));
      for (const s of batch) {
        const key = selectionKey(s);
        if (allOn) next.delete(key);
        else {
          // One option per product: selecting a second replaces the first,
          // because a line can only take one lever.
          for (const [k, v] of next) if (v.product_id === s.product_id) next.delete(k);
          next.set(key, s);
        }
      }
      return next;
    });
  }, []);

  const nodeSelections = useCallback(
    (n: GraphNode): GraphSelection[] => {
      const props = n.properties as Record<string, unknown>;
      if (n.label === "HSCode") {
        return (optionIndex.byHs.get(String(props.code)) ?? []).map(({ line, option }) => ({
          product_id: line.product_id,
          lever: option.lever,
          to_hs: option.to_hs,
          to_treatment: option.to_treatment,
        }));
      }
      if (n.label === "Treatment") {
        return (optionIndex.byTreatment.get(String(props.code)) ?? []).map(
          ({ line, option }) => ({
            product_id: line.product_id,
            lever: option.lever,
            to_hs: option.to_hs,
            to_treatment: option.to_treatment,
          }),
        );
      }
      return [];
    },
    [optionIndex],
  );

  /** Total saving a node's options are worth — drives the node's size. */
  const nodeValue = useCallback(
    (n: GraphNode): number => nodeSelections(n).length
      ? (n.label === "HSCode"
          ? optionIndex.byHs.get(String((n.properties as Record<string, unknown>).code)) ?? []
          : optionIndex.byTreatment.get(
              String((n.properties as Record<string, unknown>).code),
            ) ?? []
        ).reduce((sum, { option }) => sum + Number(option.saving), 0)
      : 0,
    [nodeSelections, optionIndex],
  );

  const maxValue = useMemo(() => {
    let max = 0;
    for (const n of visible?.nodes ?? []) max = Math.max(max, nodeValue(n));
    return max || 1;
  }, [visible, nodeValue]);

  const selected = [...picked.values()];
  const pickedKeys = new Set(picked.keys());

  if (err) return <div className="error">{err}</div>;
  if (!data || !visible || !options) {
    return (
      <div className="panel">
        <div className="skeleton" style={{ height: 20, width: 220 }} />
        <div className="skeleton" style={{ height: 520, marginTop: 16 }} />
      </div>
    );
  }

  const totals = impact?.totals;

  return (
    <div className="graph-layout">
      <div className="panel" style={{ marginTop: 0 }}>
        <div className="row">
          <div>
            <h2>Knowledge graph</h2>
            <p className="hint" style={{ margin: "4px 0 0" }}>
              Click a <b>tariff item</b> or <b>treatment</b> node to apply every option that
              moves goods onto it. Node size is the saving on offer; the panel re-costs the
              whole book through the rules engine as you toggle.
            </p>
          </div>
          <div className="spacer" />
          <span className="muted" style={{ fontSize: 12 }}>
            {visible.nodes.length} nodes · {visible.edges.length} edges
          </span>
        </div>

        <div className="legend">
          {NODE_KINDS.map((k) => {
            const on = kinds.includes(k);
            return (
              <button
                key={k}
                type="button"
                aria-pressed={on}
                onClick={() =>
                  setKinds((cur) => (on ? cur.filter((x) => x !== k) : [...cur, k]))
                }
              >
                <i style={{ background: COLORS[k] }} />
                {k}
              </button>
            );
          })}
        </div>

        <svg
          className="graph"
          viewBox={`0 0 ${W} ${H}`}
          style={{ marginTop: 12 }}
          onClick={() => setFocus(null)}
        >
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="10"
              refY="5"
              markerWidth="5"
              markerHeight="5"
              orient="auto-start-reverse"
            >
              <path d="M0,0 L10,5 L0,10 z" fill="var(--line)" />
            </marker>
          </defs>

          {visible.edges.map((e) => {
            const a = placed.get(e.source);
            const b = placed.get(e.target);
            if (!a || !b) return null;
            const hot =
              neighbourhood && (e.source === focus || e.target === focus);
            const dim = neighbourhood && !hot;
            return (
              <line
                key={e.id}
                className={`graph-edge${dim ? " dim" : ""}${hot ? " hot" : ""}`}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                stroke={hot ? "var(--accent)" : "var(--line)"}
                strokeWidth={1}
                markerEnd="url(#arrow)"
              >
                <title>{e.label}</title>
              </line>
            );
          })}

          {visible.nodes.map((n) => {
            const p = placed.get(n.id);
            if (!p) return null;
            const value = nodeValue(n);
            const actionable = value > 0;
            const selections = actionable ? nodeSelections(n) : [];
            const isPicked =
              selections.length > 0 && selections.every((s) => pickedKeys.has(selectionKey(s)));
            const dim = neighbourhood ? !neighbourhood.has(n.id) : false;
            // Width grows with the saving on offer, so the money is visible in
            // the shape of the graph before anything is clicked.
            const w = 108 + (actionable ? Math.sqrt(value / maxValue) * 54 : 0);
            const h = 26;
            const color = COLORS[n.label] ?? "#5b6470";
            return (
              <g
                key={n.id}
                className={`graph-node${dim ? " dim" : ""}${isPicked ? " picked" : ""}`}
                transform={`translate(${p.x - w / 2}, ${p.y - h / 2})`}
                onClick={(ev) => {
                  ev.stopPropagation();
                  setFocus(n.id === focus ? null : n.id);
                  if (selections.length) toggleSelections(selections);
                }}
              >
                <title>
                  {n.label}: {nodeText(n)}
                  {actionable
                    ? `\n${selections.length} line(s) can move here · ${money(value, currency)} on offer\nClick to apply`
                    : ""}
                </title>
                <rect
                  width={w}
                  height={h}
                  rx={9}
                  fill={isPicked ? color : "var(--surface)"}
                  stroke={color}
                  strokeWidth={actionable ? 1.8 : 1}
                  strokeDasharray={actionable ? undefined : "0"}
                  opacity={actionable || !options.lines.length ? 1 : 0.82}
                />
                <text
                  x={w / 2}
                  y={h / 2 + 4}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={actionable ? 600 : 450}
                  fill={isPicked ? "#fff" : "var(--ink)"}
                >
                  {nodeText(n)}
                </text>
                {actionable && (
                  <circle cx={w - 7} cy={7} r={4} fill={isPicked ? "#fff" : "var(--green)"} />
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <aside className="impact-panel">
        <h3>Batch impact</h3>
        <p className="hint" style={{ margin: "6px 0 14px" }}>
          {selected.length === 0
            ? "Nothing selected. Toggle a node with a green dot to cost it."
            : `${selected.length} line${selected.length === 1 ? "" : "s"} selected${
                busy ? " · recomputing…" : ""
              }`}
        </p>

        <label className="field" style={{ marginBottom: 14 }}>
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

        {impact?.mixed_currency && (
          <div className="notice" style={{ marginBottom: 12 }}>
            Selection spans more than one currency. Line figures are correct; totals are not
            summed across currencies.
          </div>
        )}

        {totals && !impact?.mixed_currency && (
          <>
            <div className="impact-total headline">
              <span className="k">Duty saved</span>
              <span className="v">{money(totals.saving, impact?.currency ?? currency)}</span>
            </div>
            <div className="impact-total">
              <span className="k">Duty before → after</span>
              <span className="v">
                {money(totals.duty_before, impact?.currency ?? currency)} →{" "}
                {money(totals.duty_after, impact?.currency ?? currency)}
              </span>
            </div>
            <div className="impact-total">
              <span className="k">Customer price cut</span>
              <span className="v">
                {money(totals.customer_benefit, impact?.currency ?? currency)}
              </span>
            </div>
            <div className="impact-total">
              <span className="k">Company margin uplift</span>
              <span className="v pos">
                {money(totals.company_benefit, impact?.currency ?? currency)}
              </span>
            </div>
            <div className="impact-total">
              <span className="k">Margin before → after</span>
              <span className="v">
                {money(totals.margin_before, impact?.currency ?? currency)} →{" "}
                {money(totals.margin_after, impact?.currency ?? currency)}
              </span>
            </div>
            <div className="impact-total">
              <span className="k" title="GST/HST paid at release and later reclaimed. Working capital, not margin.">
                Tax float released
              </span>
              <span className="v">
                {signedMoney(
                  Number(totals.tax_float_after) - Number(totals.tax_float_before),
                  impact?.currency ?? currency,
                )}
              </span>
            </div>
          </>
        )}

        {impact && impact.lines.length > 0 && (
          <>
            <h3 style={{ marginTop: 20 }}>Lines</h3>
            <div className="toggle-list">
              {impact.lines.map((l) => (
                <div className="toggle-row" key={`${l.product_id}-${l.lever}-${l.to_hs}`}>
                  <div className="meta">
                    <div className="sku">{l.sku ?? `#${l.product_id}`}</div>
                    <div className="sub">
                      {LEVER_LABELS[l.lever] ?? l.lever}
                      {l.to_hs && l.to_hs !== l.from_hs ? ` → ${l.to_hs}` : ""}
                      {l.to_treatment && l.lever === "tariff_treatment_claim"
                        ? ` → ${l.to_treatment}`
                        : ""}{" "}
                      · {pct(l.confidence, 0)}
                    </div>
                  </div>
                  <span className="amt">{money(l.saving, l.currency)}</span>
                </div>
              ))}
            </div>
            <div className="row" style={{ marginTop: 14 }}>
              <button className="btn ghost small" onClick={() => setPicked(new Map())}>
                Clear selection
              </button>
            </div>
          </>
        )}

        {selected.length === 0 && (
          <div className="empty" style={{ padding: "24px 0" }}>
            Nodes with a green dot have options attached.
          </div>
        )}
      </aside>
    </div>
  );
}
