import { useState } from "react";
import { api } from "../api";
import { useCosting } from "../costing";

export function Upload({ onOpenOptimizer }: { onOpenOptimizer: (id: number) => void }) {
  const { jurisdiction, jurisdictions } = useCosting();
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const current = jurisdictions.find((j) => j.iso === jurisdiction);

  async function handleFile(file: File) {
    setBusy(true);
    setErr(null);
    try {
      const result = await api.upload(file);
      // Land straight in the workbench: review what was extracted, adjust the
      // constraints, watch the figures move, then finalize.
      onOpenOptimizer(result.product.id);
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel">
      <h2>Upload a product or shipment document</h2>
      <p className="hint">
        PDF, XLSX, CSV or text, up to 20 MB. The pipeline parses it, extracts the product
        fields, classifies it against the{" "}
        <b>
          {current?.authority ?? jurisdiction} {current?.tariff_name ?? "tariff"}
        </b>
        , costs every lever, and drops you into the workbench. If the document does not say
        which country it is being imported into, the configured default is used rather than a
        guess — that choice decides every rate that follows.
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
  );
}
