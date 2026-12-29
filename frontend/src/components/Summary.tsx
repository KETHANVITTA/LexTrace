import { useEffect, useState } from "react";
import { ApiError, Doc, Summary as SummaryData, api } from "../api";

const SEVERITY_LABEL = { high: "High", medium: "Medium", low: "Low" } as const;

export function SummaryView({ doc }: { doc: Doc }) {
  const [data, setData] = useState<SummaryData | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let live = true;
    api.summary(doc.id)
      .then((s) => live && setData(s))
      .catch((e) => { if (!(e instanceof ApiError && e.status === 404) && live) setError(e.message); })
      .finally(() => live && setLoaded(true));
    return () => { live = false; };
  }, [doc.id]);

  async function generate() {
    setBusy(true);
    setError("");
    try {
      setData(await api.makeSummary(doc.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't create the summary");
    } finally {
      setBusy(false);
    }
  }

  if (doc.status !== "ready") return <p className="empty big">This document isn't ready yet.</p>;

  return (
    <div className="thread summary">
      <div className="actions">
        <button className="primary" onClick={generate} disabled={busy}>
          {busy ? "Reading the whole document…" : data ? "Regenerate summary" : "Summarize this document"}
        </button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {loaded && !data && !busy && <p className="empty">Create a summary to see the key obligations and the clauses that need attention.</p>}
      {data && (
        <>
          <section>
            <h3>Summary</h3>
            <p className="answer">{data.executive_summary || "The summary came back empty. Try regenerating it."}</p>
          </section>
          <section>
            <h3>Clauses that need attention</h3>
            {data.risks.length === 0 ? <p className="empty">No high-risk patterns found.</p> : (
              <ul className="risks">
                {data.risks.map((r, i) => (
                  <li key={i} className={`sev-${r.severity}`}>
                    <div className="riskhead">
                      <span className={`sev sev-${r.severity}`}>{SEVERITY_LABEL[r.severity]}</span>
                      <strong>{r.title}</strong>
                      {r.page ? <span className="score">page {r.page}</span> : null}
                      <span className="score">{r.source === "rules" ? "pattern match" : "AI-identified"}</span>
                    </div>
                    <p>{r.reason}</p>
                    {r.quote && <blockquote>{r.quote}</blockquote>}
                    {!r.verified && <p className="unverified">This quote wasn't found in the document. Check it before relying on it.</p>}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section>
            <h3>Obligations</h3>
            {data.obligations.length === 0 ? <p className="empty">No obligations were extracted.</p> : (
              <table className="obl">
                <thead><tr><th scope="col">Who</th><th scope="col">Must do</th><th scope="col">If not</th></tr></thead>
                <tbody>
                  {data.obligations.map((o, i) => (
                    <tr key={i}>
                      <td>{o.party}</td>
                      <td>
                        {o.obligation}
                        {o.quote && <q>{o.quote}</q>}
                        {!o.verified && <span className="unverified">Quote not found in the document</span>}
                      </td>
                      <td>{o.consequence || "Not stated"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
          <p className="verified">
            {data.stats.clauses} clauses read{data.stats.parts > 1 ? ` in ${data.stats.parts} parts` : ""}.
            {data.stats.obligations_unverified > 0 && ` ${data.stats.obligations_unverified} obligation quote(s) could not be matched to the text.`}
          </p>
        </>
      )}
    </div>
  );
}
