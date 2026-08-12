import { Recommendation } from "../api";
import { money, pct, LEVER_LABELS, STATUS_LABELS } from "../format";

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

export function Recommendations({
  recs,
  onDecide,
}: {
  recs: Recommendation[];
  onDecide?: (id: number, decision: string) => void;
}) {
  if (!recs.length) return <p className="muted">No recommendations.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th>Lever</th>
          <th>Change</th>
          <th className="num">Current duty</th>
          <th className="num">Proposed</th>
          <th className="num">Saving</th>
          <th className="num">Conf.</th>
          <th>Justification & evidence</th>
          <th>Status</th>
          {onDecide && <th>Decision</th>}
        </tr>
      </thead>
      <tbody>
        {recs.map((r) => (
          <tr key={r.id}>
            <td>
              <span className="badge lever">{LEVER_LABELS[r.lever] ?? r.lever}</span>
            </td>
            <td className="graph-path">
              {r.from_hs}
              {r.to_hs && r.to_hs !== r.from_hs ? ` → ${r.to_hs}` : ""}
            </td>
            <td className="num">{money(r.current_duty, r.currency)}</td>
            <td className="num">{money(r.proposed_duty, r.currency)}</td>
            <td className="num" style={{ color: "var(--green)", fontWeight: 650 }}>
              {money(r.saving, r.currency)}
            </td>
            <td className="num">{pct(r.confidence)}</td>
            <td>
              <div className="rationale">{r.rationale}</div>
              {r.citation && <div className="cite">Cite: {r.citation}</div>}
              <GraphPath rec={r} />
            </td>
            <td>
              <span className={`badge ${r.status}`}>{STATUS_LABELS[r.status] ?? r.status}</span>
            </td>
            {onDecide && (
              <td>
                <div className="row" style={{ flexWrap: "nowrap" }}>
                  <button className="btn ok" onClick={() => onDecide(r.id, "approve")}>
                    Approve
                  </button>
                  <button className="btn no" onClick={() => onDecide(r.id, "reject")}>
                    Reject
                  </button>
                </div>
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
