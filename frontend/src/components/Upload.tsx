import { useState } from "react";
import { api } from "../api";

export function Upload({ onOpenOptimizer }: { onOpenOptimizer: (id: number) => void }) {
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleFile(file: File) {
    setBusy(true);
    setErr(null);
    try {
      const result = await api.upload(file);
      // Land straight in the workbench: review extracted values, adjust
      // constraints/department, watch prices move, then finalize.
      onOpenOptimizer(result.product.id);
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel">
      <h2>Upload a product / shipment document</h2>
      <p className="hint">
        PDF, XLSX, or CSV (≤20 MB). The pipeline parses it, extracts product fields, runs the
        optimizer, and drops you into the what-if workbench to tune constraints and finalize.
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
          accept=".pdf,.xlsx,.xls,.csv,.txt"
          style={{ display: "none" }}
          onChange={(e) => e.target.files?.[0] && handleFile(e.target.files[0])}
        />
      </div>
      {err && (
        <div className="error" style={{ marginTop: 12 }}>
          {err}
        </div>
      )}
    </div>
  );
}
