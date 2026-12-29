import type { Doc, QueryItem } from "../api";

export const doc = (over: Partial<Doc> = {}): Doc => ({
  id: 1, name: "msa.pdf", file_type: "pdf", page_count: 2, status: "ready", error: null, counterparty: null, is_owner: true, created_at: "2026-01-01T00:00:00Z", ...over,
});

export const query = (over: Partial<QueryItem> = {}): QueryItem => ({
  id: 7,
  user_query: "When must invoices be paid?",
  llm_response: "Within thirty (30) days of receipt [1].",
  status: "answered",
  confidence_score: 0.93,
  retrieval_quality: 0.7,
  latency_ms: 12,
  my_feedback: null,
  sources: [
    { chunk_id: 1, relevance_score: 0.71, page_number: 3, citation: "Page 3, 1. Payment Terms", quote: "The Client shall pay within thirty (30) days.", cited: true },
    { chunk_id: 2, relevance_score: 0.4, page_number: 5, citation: "Page 5, 4. Termination", quote: "Either party may terminate.", cited: false },
  ],
  verification: { unsupported_sentences: [], uncited_sentences: [], unverified_quotes: [], ungrounded_numbers: [], invalid_citations: [] },
  ...over,
});
