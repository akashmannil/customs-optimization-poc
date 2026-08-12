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
  const [recs, setRecs] = useState<Recommendation[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .recommendations(status || undefined)
      .then(setRecs)
      .catch((e) => setErr(String(e)));
  }, [status]);

  useEffect(load, [load]);

  async function decide(id: number, decision: string) {
    await api.decide(id, decision);
    load();
  }

  return (
    <div className="panel">
      <div className="row">
        <h2 style={{ margin: 0 }}>Review queue</h2>
        <div className="spacer" />
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          {FILTERS.map((f) => (
            <option key={f.key} value={f.key}>
              {f.label}
            </option>
          ))}
        </select>
      </div>
      <p className="hint">
        Recommendations below the confidence threshold land here for a broker to confirm — the
        trust boundary. Approvals/rejections are logged for future fine-tuning.
      </p>
      {err && <div className="error">{err}</div>}
      <Recommendations recs={recs} onDecide={status === "needs_review" ? decide : undefined} />
    </div>
  );
}
