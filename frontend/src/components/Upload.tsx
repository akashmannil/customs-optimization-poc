import { useState } from "react";
import { api, Product, Recommendation } from "../api";
import { LEVER_LABELS, money, rate } from "../format";
import { useCosting } from "../costing";

interface Ingested {
  product: Product;
  notes: string[];
  recommendations: Recommendation[];
  extracted: Record<string, unknown>;
}

export function Upload({ onOpenOptimizer }: { onOpenOptimizer: (id: number) => void }) {
  const { jurisdiction, jurisdictions } = useCosting();
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Ingested | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const current = jurisdictions.find((j) => j.iso === jurisdiction);

  async function handleFile(file: File) {
    setBusy(true);
    setErr(null);
    setResult(null);
    try {
      const r = await api.upload(file);
      // Deliberately not auto-navigating. Ingestion makes decisions on the
      // operator's behalf — rejecting a stated tariff item, assuming an
      // importing country — and each one changes every rate that follows. They
      // get shown before anyone acts on the figures.
      setResult({
        product: r.product,
        notes: r.notes ?? [],
        recommendations: r.recommendations,
        extracted: r.extracted_fields,
      });
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="panel">
        <h2>Upload a product or shipment document</h2>
        <p className="hint">
          PDF, XLSX, CSV or text, up to 20 MB. The pipeline parses it, extracts the product
          fields, classifies it against the{" "}
          <b>
            {current?.authority ?? jurisdiction} {current?.tariff_name ?? "tariff"}
          </b>
          , costs every lever, and reports what it had to assume. If the document does not say
          which country the goods are being imported into, the configured default is used rather
          than a guess — that single choice decides every rate below it.
        </p>
        <div
          className={`dropzone ${drag ? "drag" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            if (e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]);
          }}
          onClick={() => document.getElementById("file-input")!.click()}
        >
          {busy ? "Processing…" : "Drop a file here, or click to browse"}
          <input
            id="file-input"
            type="file"
            accept=".pdf,.xlsx,.xls,.csv,.txt,.md,.docx"
            style={{ display: "none" }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleFile(f);
              e.target.value = "";
            }}
          />
        </div>
        {err && (
          <div className="error" style={{ marginTop: 14 }}>
            {err}
          </div>
        )}
      </div>

      {result && (
        <div className="panel">
          <div className="row">
            <h2>{result.product.sku ?? `#${result.product.id}`} ingested</h2>
            <div className="spacer" />
            <button className="btn" onClick={() => onOpenOptimizer(result.product.id)}>
              Open in the workbench
            </button>
          </div>

          {result.notes.length > 0 && (
            <div className="notice" style={{ marginTop: 14 }}>
              <b>What ingestion decided for you</b>
              <ul style={{ margin: "8px 0 0", paddingLeft: 18 }}>
                {result.notes.map((n, i) => (
                  <li key={i} style={{ marginTop: 4 }}>
                    {n}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="strip">
            <div className="item">
              <span className="k">Route</span>
              <span className="v">
                {result.product.origin_iso} → {result.product.dest_iso}
                {result.product.province_code ? ` (${result.product.province_code})` : ""}
              </span>
            </div>
            <div className="item">
              <span className="k">Tariff item</span>
              <span className="v mono">{result.product.current_hs_code ?? "—"}</span>
            </div>
            <div className="item">
              <span className="k">Column</span>
              <span className="v">
                <span className="badge treatment">{result.product.treatment_code ?? "—"}</span>{" "}
                <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>
                  {rate(result.product.current_duty_rate)}
                </span>
              </span>
            </div>
            <div className="item">
              <span className="k">Value / unit</span>
              <span className="v">
                {money(result.product.declared_value, result.product.currency ?? "CAD", 2)}
              </span>
            </div>
            <div className="item">
              <span className="k">Units</span>
              <span className="v">{result.product.unit_count}</span>
            </div>
          </div>

          <p className="hint" style={{ marginTop: 16 }}>
            {result.product.description}
          </p>

          {result.recommendations.length > 0 ? (
            <div className="table-wrap" style={{ marginTop: 8 }}>
              <table>
                <thead>
                  <tr>
                    <th>Lever</th>
                    <th>Change</th>
                    <th className="num">Saving</th>
                    <th>Gate</th>
                  </tr>
                </thead>
                <tbody>
                  {result.recommendations.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <span className="badge lever">{LEVER_LABELS[r.lever] ?? r.lever}</span>
                      </td>
                      <td className="graph-path">
                        {r.to_hs && r.to_hs !== r.from_hs
                          ? `${r.from_hs} → ${r.to_hs}`
                          : `${r.from_treatment} → ${r.to_treatment}`}
                      </td>
                      <td className="num pos" style={{ fontWeight: 600 }}>
                        {money(r.saving, r.currency)}
                      </td>
                      <td>
                        <span className={`badge ${r.status}`}>{r.status}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty">
              No saving found on this line — it may already be on the best column and item
              available to it.
            </p>
          )}
        </div>
      )}
    </>
  );
}
