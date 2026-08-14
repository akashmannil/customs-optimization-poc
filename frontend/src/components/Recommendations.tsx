import { useState } from "react";
import { Recommendation } from "../api";
import { LEVER_LABELS, STATUS_LABELS, day, money, pct } from "../format";
import { Cited } from "./Provenance";

function GraphPath({ rec }: { rec: Recommendation }) {
  if (!rec.graph_path?.length) return null;
  return (
    <div className="graph-path">
      {rec.graph_path.map((s, i) => (
        <span key={i}>
          {i === 0 && `(${s.from}) `}
          <b>—{s.rel}→</b> ({s.to}){" "}
        </span>
      ))}
    </div>
  );
}

function Change({ rec }: { rec: Recommendation }) {
  const movedItem = rec.to_hs && rec.to_hs !== rec.from_hs;
  const movedColumn = rec.to_treatment && rec.to_treatment !== rec.from_treatment;
  return (
    <div className="graph-path">
      {rec.from_hs}
      {movedItem ? ` → ${rec.to_hs}` : ""}
      {movedColumn && (
        <div style={{ marginTop: 3 }}>
          <span className="badge treatment">
            {rec.from_treatment} → {rec.to_treatment}
          </span>
        </div>
      )}
    </div>
  );
}

export function Recommendations({
  recs,
  onDecide,
}: {
  recs: Recommendation[];
  onDecide?: (id: number, decision: string, notes?: string) => void;
}) {
  const [busy, setBusy] = useState<number | null>(null);

  if (!recs.length) return <p className="empty">No recommendations.</p>;

  async function decide(id: number, decision: string) {
    if (!onDecide) return;
    setBusy(id);
    try {
      await onDecide(id, decision);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Lever</th>
            <th>Change</th>
            <th className="num">Current duty</th>
            <th className="num">Proposed</th>
            <th className="num">Saving</th>
            <th className="num">Conf.</th>
            <th>Justification &amp; evidence</th>
            <th>Status</th>
            {onDecide && <th>Decision</th>}
          </tr>
        </thead>
        <tbody>
          {recs.map((r) => (
            <tr key={r.id}>
              <td>
                <span className="badge lever">{LEVER_LABELS[r.lever] ?? r.lever}</span>
                {r.sku && <div className="cite">{r.sku}</div>}
              </td>
              <td>
                <Change rec={r} />
                {r.citation_id && <div className="cite">Cite: {r.citation_id}</div>}
              </td>
              <td className="num">
                {/* Hovering any figure shows the rate rows, measures and rule
                    versions it was derived from. */}
                <Cited sources={r.provenance}>{money(r.current_duty, r.currency)}</Cited>
              </td>
              <td className="num">{money(r.proposed_duty, r.currency)}</td>
              <td className="num pos" style={{ fontWeight: 600 }}>
                <Cited sources={r.provenance}>{money(r.saving, r.currency)}</Cited>
              </td>
              <td className="num">{pct(r.confidence, 0)}</td>
              <td>
                <div className="rationale">{r.rationale}</div>
                <GraphPath rec={r} />
                <div className="cite" style={{ marginTop: 3 }}>
                  Rules as of {day(r.as_of)}
                </div>
              </td>
              <td>
                <span className={`badge ${r.status}`}>{STATUS_LABELS[r.status] ?? r.status}</span>
              </td>
              {onDecide && (
                <td>
                  <div className="row tight" style={{ flexWrap: "nowrap" }}>
                    <button
                      className="btn ok small"
                      disabled={busy === r.id}
                      onClick={() => decide(r.id, "approve")}
                    >
                      Approve
                    </button>
                    <button
                      className="btn no small"
                      disabled={busy === r.id}
                      onClick={() => decide(r.id, "reject")}
                    >
                      Reject
                    </button>
                  </div>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
