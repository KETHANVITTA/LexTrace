import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Access, ApiError, Doc, Me, QueryItem, Rating, api } from "../api";

export function Chat({ doc, me, onUnauthorized }: { doc: Doc; me: Me | null; onUnauthorized: () => void }) {
  const [items, setItems] = useState<QueryItem[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const [sharing, setSharing] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  const fail = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) return onUnauthorized();
      setError(err instanceof Error ? err.message : "Something went wrong");
    },
    [onUnauthorized],
  );

  useEffect(() => {
    if (doc.status === "ready") api.conversation(doc.id).then((c) => setItems(c.queries)).catch(fail);
  }, [doc.id, doc.status, fail]);

  useEffect(() => bottom.current?.scrollIntoView?.({ block: "end" }), [items, pending]);

  async function ask(e: FormEvent) {
    e.preventDefault();
    const question = q.trim();
    if (!question || pending) return;
    setQ("");
    setError("");
    setPending(question);
    try {
      const answer = await api.ask(doc.id, question);
      setItems((x) => [...x, answer]);
    } catch (err) {
      setQ(question); // keep the text so it can be edited
      fail(err);
    } finally {
      setPending(null);
    }
  }

  const canShare = !!me?.can_share && (doc.is_owner || !!me?.is_admin);

  if (doc.status !== "ready") {
    return (
      <p className="empty big" role="status">
        {doc.status === "processing" ? "Reading this document. It will be ready to ask about in a moment." : doc.error || "This document couldn't be processed."}
      </p>
    );
  }

  return (
    <>
      {canShare && (
        <div className="subbar">
          <button className="link" onClick={() => setSharing((s) => !s)}>{sharing ? "Close sharing" : "Share"}</button>
        </div>
      )}
      {sharing && <SharePanel docId={doc.id} />}
      <div className="thread">
        {items.length === 0 && !pending && <p className="empty">Ask about payment terms, termination, liability, or any clause.</p>}
        {items.map((it) => <Exchange key={it.id} item={it} />)}
        {pending && (
          <article className="exchange">
            <p className="question">{pending}</p>
            <p className="thinking" aria-live="polite">Searching the document and checking the answer…</p>
          </article>
        )}
        <div ref={bottom} />
      </div>
      {error && <p role="alert" className="error banner">{error}</p>}
      <form className="composer" onSubmit={ask}>
        <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} placeholder="Ask a question about this document" aria-label="Question" />
        <button className="primary" disabled={!q.trim() || !!pending}>Ask</button>
      </form>
    </>
  );
}

export function SharePanel({ docId }: { docId: number }) {
  const [people, setPeople] = useState<Access[]>([]);
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => api.access(docId).then(setPeople).catch((e: Error) => setError(e.message)), [docId]);
  useEffect(() => { load(); }, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.share(docId, email.trim());
      setEmail("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't share");
    }
  }

  return (
    <section className="share">
      <form onSubmit={add}>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email of a lawyer, paralegal or viewer" aria-label="Email to share with" required />
        <button className="primary">Share read access</button>
      </form>
      {error && <p role="alert" className="error">{error}</p>}
      {people.length === 0 ? <p className="empty">Not shared with anyone.</p> : (
        <ul>
          {people.map((p) => (
            <li key={p.user_id}>
              <span>{p.email} <span className="role">{p.role}</span></span>
              <button className="link small" onClick={() => api.unshare(docId, p.user_id).then(load)}>Remove</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Exchange({ item }: { item: QueryItem }) {
  const [open, setOpen] = useState<number | null>(null);
  const parts = item.llm_response.split(/(\[\d+\])/g);
  const v = item.verification;
  const problems = [
    ...v.ungrounded_numbers.map((n) => `The figure ${n} doesn't appear in the retrieved text.`),
    ...v.unverified_quotes.map((t) => `The quote "${t.slice(0, 80)}" wasn't found in the document.`),
    ...v.unsupported_sentences.map((t) => `Not supported by the cited text: ${t.slice(0, 100)}`),
    ...v.invalid_citations.map((n) => `The answer cites source ${n}, which doesn't exist.`),
  ];
  const numbered = item.sources.map((s, i) => ({ s, n: i + 1 }));
  const cited = numbered.filter((x) => x.s.cited);
  const other = numbered.filter((x) => !x.s.cited);

  const row = ({ s, n }: { s: QueryItem["sources"][number]; n: number }) => (
    <li key={s.chunk_id} className={open === n ? "open" : ""}>
      <button className="note" onClick={() => setOpen(open === n ? null : n)} aria-expanded={open === n}>
        <span className="where"><span className="num">{n}</span>{s.citation}</span>
        <span className="score">match {Math.round(s.relevance_score * 100)}%</span>
      </button>
      {open === n && <blockquote>{s.quote}</blockquote>}
    </li>
  );

  return (
    <article className="exchange">
      <p className="question">{item.user_query}</p>
      <p className={`answer ${item.status === "no_relevant_context" ? "muted" : ""}`}>
        {parts.map((p, i) => {
          const m = /^\[(\d+)\]$/.exec(p);
          if (!m) return <span key={i}>{p}</span>;
          const n = Number(m[1]);
          return item.sources[n - 1] ? (
            <sup key={i}><button className="cite" onClick={() => setOpen(open === n ? null : n)} aria-label={`Show source ${n}`}>{n}</button></sup>
          ) : null;
        })}
      </p>
      {item.status === "low_confidence" && (
        <div className="warn" role="note">
          <strong>Check this answer before relying on it.</strong> Parts of it could not be verified against the document
          {item.confidence_score !== null && ` (confidence ${Math.round(item.confidence_score * 100)}%)`}.
          {problems.length > 0 && <ul>{problems.slice(0, 4).map((p, i) => <li key={i}>{p}</li>)}</ul>}
        </div>
      )}
      {item.status === "answered" && item.confidence_score !== null && (
        <p className="verified">Checked against the document, confidence {Math.round(item.confidence_score * 100)}%</p>
      )}
      {cited.length > 0 && <ol className="notes">{cited.map(row)}</ol>}
      {other.length > 0 && (
        <details className="more">
          <summary>{other.length} other passage{other.length > 1 ? "s" : ""} considered</summary>
          <ol className="notes">{other.map(row)}</ol>
        </details>
      )}
      <FeedbackBar item={item} />
    </article>
  );
}

const RATINGS: { value: Rating; label: string }[] = [
  { value: "helpful", label: "Helpful" },
  { value: "partially_helpful", label: "Partly helpful" },
  { value: "not_helpful", label: "Not helpful" },
];

export function FeedbackBar({ item }: { item: QueryItem }) {
  const [rating, setRating] = useState<Rating | null>(item.my_feedback?.rating ?? null);
  const [comment, setComment] = useState(item.my_feedback?.comment ?? "");
  const [saved, setSaved] = useState(!!item.my_feedback);
  const [error, setError] = useState("");

  async function save(r: Rating, c: string) {
    setError("");
    try {
      await api.rate(item.id, r, c);
      setRating(r);
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save your rating");
    }
  }

  return (
    <div className="feedback">
      <span id={`fb-${item.id}`}>Was this answer useful?</span>
      <span role="group" aria-labelledby={`fb-${item.id}`}>
        {RATINGS.map((r) => (
          <button key={r.value} className={`chip ${rating === r.value ? "on" : ""}`} aria-pressed={rating === r.value} onClick={() => save(r.value, comment)}>
            {r.label}
          </button>
        ))}
      </span>
      {rating && rating !== "helpful" && (
        <form className="fbnote" onSubmit={(e) => { e.preventDefault(); save(rating, comment); }}>
          <input value={comment} onChange={(e) => { setComment(e.target.value); setSaved(false); }} maxLength={1000} placeholder="What was missing or wrong? (optional)" aria-label="Feedback comment" />
          <button className="link" disabled={saved}>{saved ? "Saved" : "Save comment"}</button>
        </form>
      )}
      {rating === "helpful" && saved && <span className="verified">Thanks, saved.</span>}
      {error && <span role="alert" className="error">{error}</span>}
    </div>
  );
}
