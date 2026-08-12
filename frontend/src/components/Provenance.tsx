import { useCallback, useRef, useState } from "react";
import { ProvenanceItem } from "../api";

/**
 * Source attribution on hover.
 *
 * Every dollar figure in this system is produced by the rules engine from
 * specific rows: a rate on a treatment column, a surtax order, a SIMA finding, a
 * ruling — each belonging to a dated rule version. `Cited` wraps the figure and
 * shows exactly those rows, so "where did this number come from" is answered in
 * place rather than by digging through a report.
 *
 * The tooltip is positioned fixed and flipped away from the viewport edges,
 * because these live inside horizontally-scrolling tables.
 */

const KIND_LABEL: Record<string, string> = {
  tariff_rate: "Tariff rate",
  surtax: "Surtax order",
  sima_ad: "SIMA anti-dumping",
  sima_cvd: "SIMA countervailing",
  section_301: "Section 301",
  safeguard: "Safeguard",
  ruling: "Ruling",
  treatment: "Tariff treatment",
  remission: "Remission",
  program: "Relief programme",
  tax: "Tax",
};

function SourceRow({ item }: { item: ProvenanceItem }) {
  return (
    <div className={`src${item.removed ? " removed" : ""}`}>
      <div className="lbl">
        {item.label || KIND_LABEL[item.kind] || item.kind}
        {item.added && <span className="muted"> · added</span>}
      </div>
      {item.reference && <div className="ref">{item.reference}</div>}
      {item.detail && <div className="det">{item.detail}</div>}
      {item.rule_version && (
        <span className="ver">
          {item.rule_version}
          {item.effective_from ? ` · from ${item.effective_from}` : ""}
        </span>
      )}
    </div>
  );
}

export function Cited({
  children,
  sources,
  title = "How this figure was derived",
}: {
  children: React.ReactNode;
  sources: ProvenanceItem[] | null | undefined;
  title?: string;
}) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const ref = useRef<HTMLSpanElement>(null);

  const show = useCallback(() => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const width = 380;
    // Flip away from the right edge; tables scroll horizontally and a tooltip
    // clipped off-screen is worse than no tooltip.
    const x = Math.min(Math.max(12, r.left), window.innerWidth - width - 12);
    const below = r.bottom + 8;
    const y = below + 240 > window.innerHeight ? Math.max(12, r.top - 248) : below;
    setPos({ x, y });
  }, []);

  if (!sources?.length) return <>{children}</>;

  return (
    <span
      ref={ref}
      className="cited"
      tabIndex={0}
      onMouseEnter={show}
      onFocus={show}
      onMouseLeave={() => setPos(null)}
      onBlur={() => setPos(null)}
    >
      {children}
      {pos && (
        <span className="tip" role="tooltip" style={{ left: pos.x, top: pos.y }}>
          <h4>{title}</h4>
          {sources.map((s, i) => (
            <SourceRow key={i} item={s} />
          ))}
        </span>
      )}
    </span>
  );
}

/** The same content laid out inline, for detail views where hover is not enough. */
export function ProvenanceList({ sources }: { sources: ProvenanceItem[] | null | undefined }) {
  if (!sources?.length) return <p className="muted">No sources recorded.</p>;
  return (
    <div>
      {sources.map((s, i) => (
        <SourceRow key={i} item={s} />
      ))}
    </div>
  );
}
