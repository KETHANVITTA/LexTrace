export interface Me {
  id: number;
  email: string;
  role: string;
  can_upload: boolean;
  can_share: boolean;
  is_admin: boolean;
}
export interface Doc {
  id: number;
  name: string;
  file_type: string;
  page_count: number;
  status: "processing" | "ready" | "failed";
  error: string | null;
  counterparty: string | null;
  is_owner: boolean;
  created_at: string;
}
export interface Source {
  chunk_id: number;
  relevance_score: number;
  page_number: number | null;
  citation: string;
  quote: string;
  cited: boolean;
}
export interface Verification {
  unsupported_sentences: string[];
  uncited_sentences: string[];
  unverified_quotes: string[];
  ungrounded_numbers: string[];
  invalid_citations: number[];
}
export type Status = "answered" | "low_confidence" | "no_relevant_context";
export interface QueryItem {
  id: number;
  user_query: string;
  llm_response: string;
  status: Status;
  confidence_score: number | null;
  retrieval_quality: number | null;
  latency_ms: number | null;
  sources: Source[];
  verification: Verification;
  my_feedback: Feedback | null;
}
export type Rating = "helpful" | "partially_helpful" | "not_helpful";
export interface Feedback {
  query_id: number;
  rating: Rating;
  comment: string | null;
}
export interface Conversation {
  id: number;
  queries: QueryItem[];
}
export interface Access {
  user_id: number;
  email: string;
  role: string;
}

export interface Obligation {
  party: string;
  obligation: string;
  consequence: string;
  quote: string;
  page?: number;
  verified: boolean;
}
export interface RiskItem {
  title: string;
  severity: "high" | "medium" | "low";
  reason: string;
  quote: string;
  page?: number | null;
  verified: boolean;
  source: "rules" | "ai";
}
export interface Summary {
  executive_summary: string;
  obligations: Obligation[];
  risks: RiskItem[];
  stats: { clauses: number; obligations_unverified: number; parts: number };
  created_at: string;
}
export interface Segment {
  text: string;
  changed: boolean;
}
export interface CompareRow {
  status: "unchanged" | "modified" | "added" | "removed";
  label: string;
  number_a: string | null;
  number_b: string | null;
  text_a: string;
  text_b: string;
  segments_a: Segment[];
  segments_b: Segment[];
  changes: string[];
  edits: string[];
  impact: "high" | "normal";
}
export interface Comparison {
  base: { id: number; name: string };
  revised: { id: number; name: string };
  counts: Record<"unchanged" | "modified" | "added" | "removed", number>;
  summary: string;
  summary_source: "ai" | "rules";
  key_changes: string[];
  rows: CompareRow[];
}
export interface DashboardData {
  days: number;
  totals: {
    questions: number;
    by_status: Record<string, number>;
    low_confidence_rate: number | null;
    no_context_rate: number | null;
    uploads: number;
    injection_blocked: number;
    active_users: number;
    avg_confidence: number | null;
  };
  latency_ms: { p50: number | null; p95: number | null; max: number | null };
  usage: { prompt_tokens: number; completion_tokens: number; cost_usd: number | null };
  feedback: { counts: Record<string, number>; total: number; helpful_rate: number | null };
  daily: { date: string; questions: number; low_confidence: number; no_relevant_context: number; uploads: number; injection_blocked: number; active_users: number }[];
}

const TOKEN_KEY = "clause.token";
export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null) =>
  t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : "Check your input and try again";
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const json = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  auth: (mode: "login" | "register", email: string, password: string) =>
    request<{ access_token: string }>(`/auth/${mode}`, json({ email, password })),
  refresh: () => request<{ access_token: string }>("/auth/refresh", { method: "POST" }),
  me: () => request<Me>("/auth/me"),
  documents: () => request<Doc[]>("/documents"),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Doc>("/documents", { method: "POST", body: fd });
  },
  remove: (id: number) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  conversation: (id: number) => request<Conversation>(`/documents/${id}/conversation`),
  ask: (id: number, question: string) => request<QueryItem>(`/documents/${id}/ask`, json({ question })),
  access: (id: number) => request<Access[]>(`/documents/${id}/access`),
  share: (id: number, email: string) => request<Access>(`/documents/${id}/access`, json({ email })),
  summary: (id: number) => request<Summary>(`/documents/${id}/summary`),
  makeSummary: (id: number) => request<Summary>(`/documents/${id}/summary`, { method: "POST" }),
  compare: (base_id: number, revised_id: number) => request<Comparison>("/compare", json({ base_id, revised_id })),
  rate: (queryId: number, rating: Rating, comment?: string) =>
    request<Feedback>(`/queries/${queryId}/feedback`, { method: "PUT", body: JSON.stringify({ rating, comment: comment || null }) }),
  dashboard: (days: number) => request<DashboardData>(`/admin/dashboard?days=${days}`),
  unshare: (id: number, userId: number) => request<void>(`/documents/${id}/access/${userId}`, { method: "DELETE" }),
};
