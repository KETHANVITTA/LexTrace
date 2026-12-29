import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, Doc, Me, api, getToken, setToken } from "./api";
import { Chat } from "./components/Chat";
import { CompareView } from "./components/Compare";
import { DashboardView } from "./components/Dashboard";
import { SummaryView } from "./components/Summary";

type View = { kind: "doc"; id: number; tab: "ask" | "summary" } | { kind: "compare" } | { kind: "dashboard" } | { kind: "none" };

export default function App() {
  const [authed, setAuthed] = useState(!!getToken());
  return authed ? (
    <Workspace onSignOut={() => { setToken(null); setAuthed(false); }} />
  ) : (
    <SignIn onDone={() => setAuthed(true)} />
  );
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      const r = await api.auth(mode, String(f.get("email")), String(f.get("password")));
      setToken(r.access_token);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="signin">
      <h1>Clause</h1>
      <p className="lede">Ask a contract a question. Every answer points to the page it came from.</p>
      <form onSubmit={submit}>
        <label>Email<input name="email" type="email" autoComplete="email" required /></label>
        <label>
          Password
          <input name="password" type="password" minLength={8} autoComplete={mode === "login" ? "current-password" : "new-password"} required />
        </label>
        {error && <p role="alert" className="error">{error}</p>}
        <button className="primary" disabled={busy}>{mode === "login" ? "Sign in" : "Create account"}</button>
      </form>
      <button className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
        {mode === "login" ? "Need an account? Create one" : "Have an account? Sign in"}
      </button>
    </main>
  );
}

function Workspace({ onSignOut }: { onSignOut: () => void }) {
  const [me, setMe] = useState<Me | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [view, setView] = useState<View>({ kind: "none" });
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const guard = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) return onSignOut();
      setError(err instanceof Error ? err.message : "Something went wrong");
    },
    [onSignOut],
  );

  useEffect(() => {
    api.me().then(setMe).catch(guard);
    api.documents().then(setDocs).catch(guard);
    // keep the session fresh while the tab is open
    const t = setInterval(() => api.refresh().then((r) => setToken(r.access_token)).catch(() => undefined), 30 * 60 * 1000);
    return () => clearInterval(t);
  }, [guard]);

  // while any document is still being read, check again every few seconds
  const processing = docs.some((d) => d.status === "processing");
  useEffect(() => {
    if (!processing) return;
    const t = setInterval(() => api.documents().then(setDocs).catch(guard), 3000);
    return () => clearInterval(t);
  }, [processing, guard]);

  async function onUpload(file: File | undefined) {
    if (!file) return;
    setUploading(true);
    setError("");
    try {
      const d = await api.upload(file);
      setDocs((x) => [d, ...x]);
      setView({ kind: "doc", id: d.id, tab: "ask" });
    } catch (err) {
      guard(err);
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function remove(d: Doc) {
    if (!window.confirm(`Delete "${d.name}" and its conversation?`)) return;
    try {
      await api.remove(d.id);
      setDocs((x) => x.filter((y) => y.id !== d.id));
      if (view.kind === "doc" && view.id === d.id) setView({ kind: "none" });
    } catch (err) {
      guard(err);
    }
  }

  const current = view.kind === "doc" ? docs.find((d) => d.id === view.id) : undefined;
  const canDelete = me?.role !== "paralegal" && me?.role !== "viewer";

  return (
    <div className="shell">
      <aside className="rail">
        <header>
          <h1>Clause</h1>
          <button className="link" onClick={onSignOut}>Sign out</button>
        </header>
        {me && <p className="whoami">{me.email}<span className="role">{me.role}</span></p>}
        {me?.can_upload ? (
          <>
            <input ref={fileInput} type="file" hidden accept=".pdf,.docx" onChange={(e) => onUpload(e.target.files?.[0])} data-testid="file-input" />
            <button className="primary" disabled={uploading} onClick={() => fileInput.current?.click()}>
              {uploading ? "Uploading…" : "Upload PDF or DOCX"}
            </button>
          </>
        ) : (
          me && <p className="empty">Your role can't upload. Documents shared with you appear below.</p>
        )}
        {error && <p role="alert" className="error">{error}</p>}
        <nav className="tools" aria-label="Tools">
          <button className={`link ${view.kind === "compare" ? "on" : ""}`} onClick={() => setView({ kind: "compare" })}>Compare versions</button>
          {me?.is_admin && (
            <button className={`link ${view.kind === "dashboard" ? "on" : ""}`} onClick={() => setView({ kind: "dashboard" })}>Dashboard</button>
          )}
        </nav>
        <ul className="doclist">
          {docs.map((d) => (
            <li key={d.id} className={view.kind === "doc" && view.id === d.id ? "on" : ""}>
              <button className="docbtn" onClick={() => setView({ kind: "doc", id: d.id, tab: "ask" })}>
                <span className="docname">{d.name}</span>
                <span className="docmeta">
                  {d.status === "processing" ? "Reading…" : d.status === "failed" ? "Couldn't be read" : `${d.file_type.toUpperCase()}${d.page_count ? `, ${d.page_count} pages` : ""}`}
                  {!d.is_owner ? ", shared" : ""}
                </span>
              </button>
              {(d.is_owner || me?.is_admin) && canDelete && (
                <button className="link small" aria-label={`Delete ${d.name}`} onClick={() => remove(d)}>Delete</button>
              )}
            </li>
          ))}
        </ul>
        {docs.length === 0 && me && <p className="empty">No documents yet.</p>}
      </aside>

      <main className="stage">
        {view.kind === "doc" && current && (
          <>
            <header className="stagehead">
              <h2>{current.name}</h2>
              <div className="tabs" role="tablist">
                {(["ask", "summary"] as const).map((t) => (
                  <button key={t} role="tab" aria-selected={view.tab === t} className={view.tab === t ? "on" : ""} onClick={() => setView({ kind: "doc", id: current.id, tab: t })}>
                    {t === "ask" ? "Ask" : "Summary"}
                  </button>
                ))}
              </div>
            </header>
            {view.tab === "ask" ? <Chat key={current.id + current.status} doc={current} me={me} onUnauthorized={onSignOut} /> : <SummaryView key={current.id} doc={current} />}
          </>
        )}
        {view.kind === "compare" && (
          <>
            <header className="stagehead"><h2>Compare versions</h2></header>
            <CompareView docs={docs} />
          </>
        )}
        {view.kind === "dashboard" && (
          <>
            <header className="stagehead"><h2>Dashboard</h2></header>
            <DashboardView />
          </>
        )}
        {(view.kind === "none" || (view.kind === "doc" && !current)) && (
          <p className="empty big">Choose a document on the left{me?.can_upload ? ", or upload one" : ""}.</p>
        )}
      </main>
    </div>
  );
}
