import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  Guidance,
  IngestResult,
  RuleChange,
  RuleDiff,
  RuleVersion,
  RulesConfig,
  TimelineEntry,
} from "../api";
import { STATUS_LABELS, TARGET_LABELS, day, pct, rate, today } from "../format";
import { useCosting } from "../costing";

/**
 * The rules console.
 *
 * Answers three questions, in the order an operator asks them:
 *   1. Which rules are in force, and since when?          (Timeline / Diff)
 *   2. What has the model proposed, and is it trustworthy? (Ingest / Review)
 *   3. What is the model being told about our house rules? (Guidance)
 *
 * The grounding indicator on each proposal is the important one: it says whether
 * the figure in the proposal actually appears in the sentence the model quoted
 * as its source. An ungrounded figure is the failure mode this whole layer
 * exists to catch, so it is the most visible thing on the card.
 */

type Section = "timeline" | "ingest" | "review" | "guidance";

const SECTIONS: { key: Section; label: string }[] = [
  { key: "timeline", label: "Timeline & diff" },
  { key: "ingest", label: "Ingest a rule source" },
  { key: "review", label: "Review proposals" },
  { key: "guidance", label: "Model guidance" },
];

const SCOPES = ["extraction", "explain", "rule_ingest", "classification"] as const;

/* ------------------------------------------------------------------ */
/* Timeline & diff                                                     */
/* ------------------------------------------------------------------ */
function Timeline({ onOpen }: { onOpen: (id: number) => void }) {
  const { jurisdiction, asOf } = useCosting();
  const [entries, setEntries] = useState<TimelineEntry[] | null>(null);
  const [diff, setDiff] = useState<RuleDiff | null>(null);
  const [left, setLeft] = useState("2025-06-01");
  const [right, setRight] = useState(asOf || today());
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    api.ruleTimeline(jurisdiction).then(setEntries).catch((e) => setErr(String(e)));
  }, [jurisdiction]);

  useEffect(load, [load]);

  const compare = () =>
    api
      .ruleDiff(jurisdiction, left, right)
      .then(setDiff)
      .catch((e) => setErr(String(e)));

  return (
    <>
      {err && <div className="error">{err}</div>}
      <div className="panel">
        <h2>What changed, and when</h2>
        <p className="hint">
          Every rule version is a dated bundle. Activating one closes the rows it replaces
          rather than overwriting them, which is why any past duty figure is still
          reproducible — and why an activation can be rolled back.
        </p>
        {!entries && <div className="skeleton" style={{ height: 180 }} />}
        {entries && (
          <div className="timeline">
            {entries.map((v) => (
              <div
                key={v.id}
                className={`timeline-item ${v.status}`}
                style={{ cursor: "pointer" }}
                onClick={() => onOpen(v.id)}
              >
                <div className="row tight">
                  <span className="mono">{v.label}</span>
                  <span className={`badge ${v.status}`}>
                    {STATUS_LABELS[v.status] ?? v.status}
                  </span>
                  {v.jurisdiction_iso && <span className="badge treatment">{v.jurisdiction_iso}</span>}
                  <span className="muted">in force from {day(v.effective_from)}</span>
                  {v.effective_to && <span className="muted">→ {day(v.effective_to)}</span>}
                </div>
                <div style={{ marginTop: 4 }}>{v.title}</div>
                <div className="cite">
                  {v.source_kind}
                  {v.source_ref ? ` · ${v.source_ref}` : ""}
                  {v.applied_changes ? ` · ${v.applied_changes} change(s) applied` : ""}
                  {v.targets?.length ? ` · ${v.targets.map((t) => TARGET_LABELS[t] ?? t).join(", ")}` : ""}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel">
        <h2>Compare two costing dates</h2>
        <p className="hint">
          Not "what did the notice say", but "which of my lines moves" — the question a broker
          actually asks when a new edition lands.
        </p>
        <div className="row">
          <label className="field">
            From
            <input type="date" value={left} onChange={(e) => setLeft(e.target.value)} />
          </label>
          <label className="field">
            To
            <input type="date" value={right} onChange={(e) => setRight(e.target.value)} />
          </label>
          <button className="btn" onClick={compare} style={{ alignSelf: "flex-end" }}>
            Compare
          </button>
        </div>

        {diff && (
          <div style={{ marginTop: 18 }}>
            {diff.rates.changed.length === 0 &&
              diff.rates.added.length === 0 &&
              diff.measures.added.length === 0 &&
              diff.measures.removed.length === 0 && (
                <p className="empty">No rate or measure differences between these dates.</p>
              )}
            {diff.rates.changed.length > 0 && (
              <>
                <h3 style={{ marginTop: 8 }}>Rates changed</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Tariff item</th>
                        <th>Column</th>
                        <th className="num">Was</th>
                        <th className="num">Now</th>
                      </tr>
                    </thead>
                    <tbody>
                      {diff.rates.changed.map((c) => (
                        <tr key={`${c.hs_code}-${c.treatment_code}`}>
                          <td className="mono">{c.hs_code}</td>
                          <td>
                            <span className="badge treatment">{c.treatment_code}</span>
                          </td>
                          <td className="num">{rate(c.from_ad_valorem)}</td>
                          <td
                            className="num"
                            style={{
                              color:
                                Number(c.to_ad_valorem) < Number(c.from_ad_valorem)
                                  ? "var(--green)"
                                  : "var(--red)",
                              fontWeight: 600,
                            }}
                          >
                            {rate(c.to_ad_valorem)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            {diff.measures.added.length > 0 && (
              <>
                <h3 style={{ marginTop: 18 }}>Measures newly in force</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Kind</th>
                        <th>Origin</th>
                        <th>Covers</th>
                        <th className="num">Rate</th>
                        <th>Authority</th>
                      </tr>
                    </thead>
                    <tbody>
                      {diff.measures.added.map((m) => (
                        <tr key={m.id}>
                          <td>
                            <span className="badge measure">{m.kind}</span>
                          </td>
                          <td>{m.origin_iso}</td>
                          <td className="mono">{m.hs_prefix}</td>
                          <td className="num">{rate(m.ad_valorem)}</td>
                          <td className="cite">{m.authority_ref}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            {diff.rates.added.length > 0 && (
              <p className="cite" style={{ marginTop: 14 }}>
                {diff.rates.added.length} rate row(s) exist on {diff.to} that did not on {diff.from}.
              </p>
            )}
          </div>
        )}
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Ingest                                                              */
/* ------------------------------------------------------------------ */
function Ingest({
  config,
  onDone,
}: {
  config: RulesConfig | null;
  onDone: (versionId: number) => void;
}) {
  const { jurisdiction } = useCosting();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<IngestResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function run(fn: () => Promise<IngestResult>) {
    setBusy(true);
    setErr(null);
    setResult(null);
    try {
      const r = await fn();
      setResult(r);
      if (r.version) onDone(r.version.id);
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="panel">
        <h2>Read a customs instrument</h2>
        <p className="hint">
          The local model reads a tariff edition, surtax order, SIMA finding or tax notice and
          proposes dated rule changes. Every proposal must quote the sentence it came from, and
          a proposal whose figure is not in its own quote is flagged automatically. Nothing here
          affects a duty figure until a person approves it and the version is activated.
        </p>

        <div className="row" style={{ marginBottom: 14 }}>
          <span className={`chip ${config?.local_first ? "ok" : "warn"}`}>
            <i className="dot" />
            {config?.local_first
              ? `${config.llm_provider} — stays on this machine`
              : `${config?.llm_provider} — sends text off this machine`}
          </span>
          <span className={`chip ${config?.allow_remote_rule_fetch ? "" : "warn"}`}>
            URL fetch {config?.allow_remote_rule_fetch ? "enabled" : "disabled"}
          </span>
        </div>

        <label className="field" style={{ marginBottom: 12 }}>
          Title
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Customs Notice CN-2026-XX"
          />
        </label>

        <label className="field">
          Paste the instrument
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Effective 2027-01-01, the Most-Favoured-Nation rate for tariff item 3926.90.99.90 is reduced to 4.5%…"
          />
        </label>

        <div className="row" style={{ marginTop: 12 }}>
          <button
            className="btn"
            disabled={busy || !text.trim() || !title.trim()}
            onClick={() =>
              run(() =>
                api.ingestRules({
                  title,
                  text,
                  jurisdiction_iso: jurisdiction,
                  created_by: "admin",
                }),
              )
            }
          >
            {busy ? "Reading…" : "Read pasted text"}
          </button>

          <input
            ref={fileRef}
            type="file"
            accept=".txt,.pdf,.csv,.xlsx,.docx,.md"
            style={{ display: "none" }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) run(() => api.ingestRuleFile(f, title || f.name, jurisdiction));
              e.target.value = "";
            }}
          />
          <button className="btn ghost" disabled={busy} onClick={() => fileRef.current?.click()}>
            Upload a file
          </button>
        </div>

        <div className="row" style={{ marginTop: 18, alignItems: "flex-end" }}>
          <label className="field" style={{ flex: 1, minWidth: 260 }}>
            Or fetch a URL
            {!config?.allow_remote_rule_fetch && (
              <span className="cite">
                Disabled. Set <code>ALLOW_REMOTE_RULE_FETCH=true</code> to enable; only hosts on
                the allowlist ({config?.fetch_allowlist.join(", ")}) are reachable.
              </span>
            )}
            <input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={!config?.allow_remote_rule_fetch}
              placeholder="https://www.cbsa-asfc.gc.ca/…"
            />
          </label>
          <button
            className="btn ghost"
            disabled={busy || !url.trim() || !title.trim() || !config?.allow_remote_rule_fetch}
            onClick={() =>
              run(() =>
                api.ingestRules({
                  title,
                  url,
                  jurisdiction_iso: jurisdiction,
                  created_by: "admin",
                }),
              )
            }
          >
            Fetch
          </button>
        </div>

        {err && (
          <div className="error" style={{ marginTop: 14 }}>
            {err}
          </div>
        )}
        {result && (
          <div className={result.duplicate ? "notice" : "success"} style={{ marginTop: 14 }}>
            {result.message}
            {result.summary && (
              <div style={{ marginTop: 6 }}>
                {result.summary.proposed} proposed · {result.summary.grounded} grounded in the
                source text · {result.summary.needs_attention} needing attention.
              </div>
            )}
            {result.truncated && (
              <div style={{ marginTop: 6 }}>
                The source was longer than the configured limit and was truncated.
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Review                                                              */
/* ------------------------------------------------------------------ */
function grounding(change: RuleChange) {
  const g = change.validation?.grounding;
  if (!g?.checked) return { cls: "neutral", label: "No source quoted", tone: "warn" as const };
  if (g.no_numeric_fields)
    return { cls: "neutral", label: "No figure to verify", tone: "" as const };
  if (g.grounded) return { cls: "grounded", label: "Figure found in source", tone: "ok" as const };
  return {
    cls: "ungrounded",
    label: `Figure NOT in source (${(g.ungrounded_fields ?? []).join(", ")})`,
    tone: "bad" as const,
  };
}

function Proposal({ change, onReviewed }: { change: RuleChange; onReviewed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const g = grounding(change);
  const settled = change.status !== "proposed";

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setErr(null);
    try {
      await api.reviewRuleChange(change.id, decision, notes || undefined);
      onReviewed();
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }

  const problems = [
    ...(change.validation?.errors ?? []),
    ...(change.validation?.reference_problems ?? []),
  ];

  return (
    <div className={`proposal ${g.cls}`}>
      <div className="row tight">
        <span className="badge lever">{TARGET_LABELS[change.target] ?? change.target}</span>
        {change.operation === "close" && <span className="badge superseded">close</span>}
        <span className={`chip ${g.tone}`}>{g.label}</span>
        <span className="muted" style={{ fontSize: 12 }}>
          confidence {pct(change.confidence, 0)}
        </span>
        <div className="spacer" />
        <span className={`badge ${change.status}`}>
          {STATUS_LABELS[change.status] ?? change.status}
        </span>
      </div>

      {change.rationale && <p style={{ margin: "10px 0 0", fontSize: 13 }}>{change.rationale}</p>}
      {change.source_excerpt && <div className="excerpt">“{change.source_excerpt}”</div>}

      <pre>{JSON.stringify(change.payload, null, 2)}</pre>

      {problems.length > 0 && (
        <div className="error" style={{ marginTop: 10 }}>
          {problems.map((p, i) => (
            <div key={i}>{p}</div>
          ))}
        </div>
      )}

      {!settled && (
        <div className="row" style={{ marginTop: 12 }}>
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Review note (optional)"
            style={{ flex: 1, minWidth: 200 }}
          />
          <button
            className="btn ok small"
            disabled={busy || !change.validation?.schema_ok}
            title={
              change.validation?.schema_ok
                ? undefined
                : "This proposal fails validation and cannot be approved."
            }
            onClick={() => decide("approve")}
          >
            Approve
          </button>
          <button className="btn no small" disabled={busy} onClick={() => decide("reject")}>
            Reject
          </button>
        </div>
      )}
      {change.review_notes && (
        <p className="cite" style={{ marginTop: 8 }}>
          {change.reviewed_by}: {change.review_notes}
        </p>
      )}
      {err && (
        <div className="error" style={{ marginTop: 10 }}>
          {err}
        </div>
      )}
    </div>
  );
}

function Review({ openVersion }: { openVersion: number | null }) {
  const { jurisdiction } = useCosting();
  const [versions, setVersions] = useState<RuleVersion[] | null>(null);
  const [selected, setSelected] = useState<number | null>(openVersion);
  const [version, setVersion] = useState<RuleVersion | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadList = useCallback(() => {
    api
      .ruleVersions(undefined, jurisdiction)
      .then((v) => {
        setVersions(v);
        setSelected((cur) => cur ?? v.find((x) => x.status === "draft")?.id ?? v[0]?.id ?? null);
      })
      .catch((e) => setErr(String(e)));
  }, [jurisdiction]);

  const loadVersion = useCallback(() => {
    if (selected == null) return;
    api.ruleVersion(selected).then(setVersion).catch((e) => setErr(String(e)));
  }, [selected]);

  useEffect(loadList, [loadList]);
  useEffect(loadVersion, [loadVersion]);
  useEffect(() => {
    if (openVersion != null) setSelected(openVersion);
  }, [openVersion]);

  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      await fn();
      setMsg(ok);
      loadList();
      loadVersion();
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }

  const approved = version?.changes?.filter((c) => c.status === "approved").length ?? 0;
  const pending = version?.changes?.filter((c) => c.status === "proposed").length ?? 0;

  return (
    <div className="panel">
      <div className="row">
        <div>
          <h2>Proposals</h2>
          <p className="hint" style={{ margin: "4px 0 0" }}>
            A proposal is inert. Approving it marks it ready; activating the version is what
            writes it into the rate tables — and even then, by closing the row it replaces
            rather than overwriting it.
          </p>
        </div>
        <div className="spacer" />
        <select
          value={selected ?? ""}
          onChange={(e) => setSelected(Number(e.target.value) || null)}
          style={{ minWidth: 280 }}
        >
          {(versions ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {v.label} · {v.status} · {v.change_count ?? 0} change(s)
            </option>
          ))}
        </select>
      </div>

      {msg && (
        <div className="success" style={{ marginTop: 14 }}>
          {msg}
        </div>
      )}
      {err && (
        <div className="error" style={{ marginTop: 14 }}>
          {err}
        </div>
      )}

      {version && (
        <>
          <div className="strip">
            <div className="item">
              <span className="k">Version</span>
              <span className="v mono">{version.label}</span>
            </div>
            <div className="item">
              <span className="k">Status</span>
              <span className="v">
                <span className={`badge ${version.status}`}>
                  {STATUS_LABELS[version.status] ?? version.status}
                </span>
              </span>
            </div>
            <div className="item">
              <span className="k">In force from</span>
              <span className="v">{day(version.effective_from)}</span>
            </div>
            <div className="item">
              <span className="k">Proposed / approved</span>
              <span className="v">
                {pending} / {approved}
              </span>
            </div>
          </div>

          <div className="row" style={{ marginTop: 14 }}>
            <button
              className="btn"
              disabled={busy || approved === 0 || version.status === "active"}
              title={
                approved === 0
                  ? "Approve at least one proposal first."
                  : version.status === "active"
                    ? "Already in force."
                    : undefined
              }
              onClick={() =>
                act(
                  () => api.activateVersion(version.id),
                  `Activated ${version.label}. Its changes are in force from ${version.effective_from}.`,
                )
              }
            >
              Activate version
            </button>
            <button
              className="btn ghost"
              disabled={busy || version.status !== "active"}
              onClick={() =>
                act(
                  () => api.rollbackVersion(version.id),
                  `Rolled ${version.label} back. Inserted rows removed, closed rows re-opened.`,
                )
              }
            >
              Roll back
            </button>
          </div>

          <div style={{ marginTop: 18 }}>
            {(version.changes ?? []).length === 0 && (
              <p className="empty">No proposals on this version yet.</p>
            )}
            {(version.changes ?? []).map((c) => (
              <Proposal
                key={c.id}
                change={c}
                onReviewed={() => {
                  loadVersion();
                  loadList();
                }}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Guidance                                                            */
/* ------------------------------------------------------------------ */
function GuidancePanel() {
  const { jurisdiction } = useCosting();
  const [scope, setScope] = useState<(typeof SCOPES)[number]>("explain");
  const [rows, setRows] = useState<Guidance[] | null>(null);
  const [preview, setPreview] = useState("");
  const [draft, setDraft] = useState({ title: "", body: "", priority: 50 });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.guidance(scope, jurisdiction).then(setRows).catch((e) => setErr(String(e)));
    api
      .guidancePreview(scope, jurisdiction)
      .then((p) => setPreview(p.prompt_fragment))
      .catch(() => {});
  }, [scope, jurisdiction]);

  useEffect(load, [load]);

  async function add() {
    setBusy(true);
    setErr(null);
    try {
      await api.createGuidance({
        scope,
        title: draft.title,
        body: draft.body,
        jurisdiction_iso: jurisdiction,
        priority: draft.priority,
        active: true,
        created_by: "admin",
      });
      setDraft({ title: "", body: "", priority: 50 });
      load();
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="panel">
        <div className="row">
          <div>
            <h2>Model guidance</h2>
            <p className="hint" style={{ margin: "4px 0 0" }}>
              House rules the local model is steered with, editable without a deploy. Guidance
              changes how documents are read and how justifications are worded — it never
              reaches the rules engine, so it can produce a poor explanation but never a wrong
              number.
            </p>
          </div>
          <div className="spacer" />
          <span className="segmented">
            {SCOPES.map((s) => (
              <button key={s} aria-pressed={scope === s} onClick={() => setScope(s)}>
                {s.replace("_", " ")}
              </button>
            ))}
          </span>
        </div>

        {err && (
          <div className="error" style={{ marginTop: 12 }}>
            {err}
          </div>
        )}

        {!rows && <div className="skeleton" style={{ height: 120, marginTop: 16 }} />}
        {rows && rows.length === 0 && <p className="empty">No guidance for this scope yet.</p>}
        {rows?.map((g) => (
          <div className="proposal neutral" key={g.id}>
            <div className="row tight">
              <b>{g.title}</b>
              {g.jurisdiction_iso && <span className="badge treatment">{g.jurisdiction_iso}</span>}
              <span className="muted" style={{ fontSize: 12 }}>
                priority {g.priority}
              </span>
              <div className="spacer" />
              <button
                className="btn ghost small"
                onClick={() => api.updateGuidance(g.id, { active: !g.active }).then(load)}
              >
                {g.active ? "Disable" : "Enable"}
              </button>
              <button className="btn no small" onClick={() => api.deleteGuidance(g.id).then(load)}>
                Delete
              </button>
            </div>
            <p style={{ margin: "8px 0 0", fontSize: 13, opacity: g.active ? 1 : 0.5 }}>{g.body}</p>
          </div>
        ))}

        <h3 style={{ marginTop: 22 }}>Add a house rule</h3>
        <div className="row" style={{ marginTop: 10, alignItems: "flex-start" }}>
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            Title
            <input
              value={draft.title}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              placeholder="Name the surtax order when one is escaped"
            />
          </label>
          <label className="field" style={{ width: 110 }}>
            Priority
            <input
              type="number"
              value={draft.priority}
              onChange={(e) => setDraft({ ...draft, priority: Number(e.target.value) })}
            />
          </label>
        </div>
        <label className="field" style={{ marginTop: 10 }}>
          Instruction
          <textarea
            value={draft.body}
            onChange={(e) => setDraft({ ...draft, body: e.target.value })}
            style={{ minHeight: 90 }}
          />
        </label>
        <div className="row" style={{ marginTop: 10 }}>
          <button
            className="btn"
            disabled={busy || !draft.title.trim() || !draft.body.trim()}
            onClick={add}
          >
            Add guidance
          </button>
        </div>
      </div>

      <div className="panel">
        <h2>What the model actually receives</h2>
        <p className="hint">
          The assembled prompt fragment for <b>{scope}</b>. Steering you cannot read is steering
          you cannot debug.
        </p>
        <pre
          style={{
            margin: 0,
            padding: "14px 16px",
            background: "var(--surface-sunken)",
            borderRadius: "var(--radius)",
            fontSize: 12,
            lineHeight: 1.6,
            whiteSpace: "pre-wrap",
          }}
        >
          {preview || "(no active guidance for this scope)"}
        </pre>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ */
export function RulesConsole() {
  const [section, setSection] = useState<Section>("timeline");
  const [config, setConfig] = useState<RulesConfig | null>(null);
  const [openVersion, setOpenVersion] = useState<number | null>(null);

  useEffect(() => {
    api.rulesConfig().then(setConfig).catch(() => {});
  }, []);

  const jump = useMemo(
    () => (id: number) => {
      setOpenVersion(id);
      setSection("review");
    },
    [],
  );

  return (
    <>
      <div className="row" style={{ marginBottom: 18 }}>
        <span className="segmented">
          {SECTIONS.map((s) => (
            <button key={s.key} aria-pressed={section === s.key} onClick={() => setSection(s.key)}>
              {s.label}
            </button>
          ))}
        </span>
      </div>

      <div className="view" key={section}>
        {section === "timeline" && <Timeline onOpen={jump} />}
        {section === "ingest" && <Ingest config={config} onDone={jump} />}
        {section === "review" && <Review openVersion={openVersion} />}
        {section === "guidance" && <GuidancePanel />}
      </div>
    </>
  );
}
