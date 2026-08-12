import { useEffect, useMemo, useState } from "react";
import { api, GraphData, GraphNode } from "../api";

const COLS = ["Product", "HSCode", "Ruling", "TradeAgreement", "Country", "Department", "Shipment"];
const COLORS: Record<string, string> = {
  Product: "#4f46e5",
  HSCode: "#0891b2",
  Ruling: "#b45309",
  TradeAgreement: "#7c3aed",
  Country: "#047857",
  Department: "#db2777",
  Shipment: "#475569",
};

function nodeLabel(n: GraphNode): string {
  const p = n.properties as Record<string, unknown>;
  const raw = String(p.code ?? p.iso ?? p.sku ?? p.citation ?? p.ref ?? p.name ?? p.id ?? n.id);
  return raw.length > 18 ? raw.slice(0, 17) + "…" : raw;
}

const COL_W = 165;
const NODE_W = 132;
const NODE_H = 26;

export function GraphExplorer() {
  const [data, setData] = useState<GraphData | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.graph().then(setData).catch((e) => setErr(String(e)));
  }, []);

  const layout = useMemo(() => {
    if (!data) return null;
    const byLabel = new Map<string, GraphNode[]>();
    for (const n of data.nodes) {
      const key = COLS.includes(n.label) ? n.label : "Shipment";
      (byLabel.get(key) ?? byLabel.set(key, []).get(key)!).push(n);
    }
    const maxCount = Math.max(1, ...COLS.map((c) => byLabel.get(c)?.length ?? 0));
    const height = Math.max(560, maxCount * 40 + 40);
    const width = COLS.length * COL_W;
    const pos = new Map<number, { x: number; y: number; color: string }>();
    COLS.forEach((label, ci) => {
      const list = byLabel.get(label) ?? [];
      const x = ci * COL_W + COL_W / 2;
      list.forEach((n, j) => {
        const y = ((j + 1) / (list.length + 1)) * height;
        pos.set(n.id, { x, y, color: COLORS[label] });
      });
    });
    return { pos, height, width };
  }, [data]);

  if (err) return <div className="error">{err}</div>;
  if (!data || !layout) return <p className="muted">Loading graph…</p>;

  return (
    <div className="panel">
      <div className="row">
        <h2 style={{ margin: 0 }}>Knowledge graph</h2>
        <div className="spacer" />
        <span className="muted">
          {data.nodes.length} nodes · {data.edges.length} edges
        </span>
      </div>
      <p className="hint">
        Nodes are entities; edges are the customs relationships retrieval and reasoning traverse.
      </p>
      <div style={{ overflowX: "auto" }}>
        <svg className="graph" viewBox={`0 0 ${layout.width} ${layout.height}`}>
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M0,0 L10,5 L0,10 z" fill="#cbd5e1" />
            </marker>
          </defs>
          {data.edges.map((e) => {
            const a = layout.pos.get(e.source);
            const b = layout.pos.get(e.target);
            if (!a || !b) return null;
            return (
              <line
                key={e.id}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                stroke="#cbd5e1"
                strokeWidth={1}
                markerEnd="url(#arrow)"
              >
                <title>{e.label}</title>
              </line>
            );
          })}
          {COLS.map((label, ci) => (
            <text
              key={label}
              x={ci * COL_W + COL_W / 2}
              y={18}
              textAnchor="middle"
              fontSize={11}
              fontWeight={700}
              fill={COLORS[label]}
            >
              {label}
            </text>
          ))}
          {data.nodes.map((n) => {
            const p = layout.pos.get(n.id);
            if (!p) return null;
            return (
              <g key={n.id} transform={`translate(${p.x - NODE_W / 2}, ${p.y - NODE_H / 2})`}>
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx={6}
                  fill="#fff"
                  stroke={p.color}
                  strokeWidth={1.5}
                />
                <text x={NODE_W / 2} y={NODE_H / 2 + 4} textAnchor="middle" fontSize={11} fill="#0f172a">
                  {nodeLabel(n)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="legend">
        {COLS.map((c) => (
          <span key={c}>
            <i style={{ background: COLORS[c] }} /> {c}
          </span>
        ))}
      </div>
    </div>
  );
}
