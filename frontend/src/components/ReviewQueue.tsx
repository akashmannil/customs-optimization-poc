import { useCallback, useEffect, useState } from "react";
import { api, Recommendation } from "../api";
import { Recommendations } from "./Recommendations";

const FILTERS = [
  { key: "needs_review", label: "Needs review" },
  { key: "auto_approved", label: "Auto-approved" },
  { key: "broker_approved", label: "Broker-approved" },
  { key: "rejected", label: "Rejected" },
  { key: "superseded", label: "Superseded (history)" },
  { key: "", label: "All active" },
];

export function ReviewQueue() {
  const [status, setStatus] = useState("needs_review");
  const [recs, setRecs] = useState<Recommendation[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    setRecs(null);
    api
      .recommendations(status || undefined)
      .then(setRecs)
      .catch((e) => setErr(String(e)));
  }, [status]);

  useEffect(load, [load]);

  const decide = async (id: number, decision: string, notes?: string) => {
    await api.decide(id, decision, notes);
    load();
  };

  return (
    <div className="panel">
      <div className="row">
        <div>
          <h2>Review queue</h2>
          <p className="hint" style={{ margin: "4px 0 0" }}>
            Two things land here: recommendations whose structural confidence is below the
            threshold, and programme levers — duties relief, drawback, remission, bonded
            deferral — whose arithmetic is exact but whose eligibility is discretionary, so they
            never auto-approve however well-evidenced they are. Decisions are recorded and never
            deleted; superseded rows stay as history.
          </p>
        </div>
        <div className="spacer" />
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          {FILTERS.map((f) => (
            <option key={f.key} value={f.key}>
              {f.label}
            </option>
          ))}
        </select>
      </div>

      {err && <div className="error">{err}</div>}
      {!recs && <div className="skeleton" style={{ height: 200, marginTop: 16 }} />}
      {recs && (
        <div style={{ marginTop: 14 }}>
          <Recommendations recs={recs} onDecide={status === "needs_review" ? decide : undefined} />
        </div>
      )}
    </div>
  );
}
