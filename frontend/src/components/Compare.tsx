import { useState } from "react";
import { Comparison, CompareRow, Doc, Segment, api } from "../api";

const STATUS_LABEL: Record<CompareRow["status"], string> = {
  unchanged: "Unchanged",
  modified: "Modified",
  added: "Added",
  removed: "Removed",
};

function Text({ segments, fallback }: { segments: Segment[]; fallback: string }) {
  if (segments.length === 0) return <>{fallback}</>;
  return (
    <>
      {segments.map((s, i) => (s.changed ? <mark key={i}>{s.text} </mark> : <span key={i}>{s.text} </span>))}
    </>
  );
}

export function CompareView({ docs }: { docs: Doc[] }) {
  const ready = docs.filter((d) => d.status === "ready");
  const [base, setBase] = useState<number | "">("");
  const [revised, setRevised] = useState<number | "">("");
  const [result, setResult] = useState<Comparison | null>(null);
  const [showSame, setShowSame] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run() {
    if (base === "" || revised === "") return;
    setBusy(true);
    setError("");
    try {
      setResult(await api.compare(base, revised));
    } catch (e) {
      setResult(null);
      setError(e instanceof Error ? e.message : "Couldn't compare these documents");
    } finally {
      setBusy(false);
    }
  }

  const rows = result ? result.rows.filter((r) => showSame || r.status !== "unchanged") : [];

  return (
    <div className="thread compare">
      <p className="empty">Upload both versions first, then choose the original and the revised one.</p>
      <div className="pick">
        <label>Original version
          <select value={base} onChange={(e) => setBase(e.target.value ? Number(e.target.value) : "")}>
            <option value="">Choose a document</option>
            {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
        <label>Revised version
          <select value={revised} onChange={(e) => setRevised(e.target.value ? Number(e.target.value) : "")}>
            <option value="">Choose a document</option>
            {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
        <button className="primary" onClick={run} disabled={busy || base === "" || revised === "" || base === revised}>
          {busy ? "Comparing…" : "Compare versions"}
        </button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {result && (
        <>
          <section className="changes">
            <p className="answer">{result.summary}</p>
            <p className="tally">
              {(["modified", "added", "removed", "unchanged"] as const).map((k) => (
                <span key={k} className={`tag st-${k}`}>{result.counts[k]} {k}</span>
              ))}
            </p>
            {result.key_changes.length > 0 && (
              <ul className="keychanges">{result.key_changes.map((c, i) => <li key={i}>{c}</li>)}</ul>
            )}
            <label className="toggle">
              <input type="checkbox" checked={showSame} onChange={(e) => setShowSame(e.target.checked)} /> Show unchanged clauses
            </label>
          </section>
          <div className="sides" role="table" aria-label="Clause comparison">
            <div className="sidehead" role="row">
              <span role="columnheader">{result.base.name}</span>
              <span role="columnheader">{result.revised.name}</span>
            </div>
            {rows.map((r, i) => (
              <section key={i} className={`crow st-${r.status}`} role="row">
                <header>
                  <strong>{(r.number_b || r.number_a) ? `${r.number_b || r.number_a}. ` : ""}{r.label}</strong>
                  <span className="tag">{STATUS_LABEL[r.status]}</span>
                  {r.impact === "high" && <span className="sev sev-high">Review closely</span>}
                </header>
                <div className="cols">
                  <p role="cell">{r.status === "added" ? <em>Not in this version</em> : <Text segments={r.segments_a} fallback={r.text_a} />}</p>
                  <p role="cell">{r.status === "removed" ? <em>Removed in this version</em> : <Text segments={r.segments_b} fallback={r.text_b} />}</p>
                </div>
              </section>
            ))}
            {rows.length === 0 && <p className="empty">No differences to show.</p>}
          </div>
        </>
      )}
    </div>
  );
}
