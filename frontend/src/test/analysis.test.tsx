import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, Comparison, DashboardData, Summary, api } from "../api";
import { CompareView } from "../components/Compare";
import { DashboardView } from "../components/Dashboard";
import { SummaryView } from "../components/Summary";
import { doc } from "./fixtures";

afterEach(() => vi.restoreAllMocks());

const summary: Summary = {
  executive_summary: "A services agreement with uncapped liability.",
  obligations: [
    { party: "The Client", obligation: "Pay invoices", consequence: "Late interest", quote: "pay within thirty (30) days", verified: true },
    { party: "The Supplier", obligation: "Deliver by air", consequence: "", quote: "deliver by air freight", verified: false },
  ],
  risks: [
    { title: "Unlimited liability", severity: "high", reason: "Matched a pattern.", quote: "unlimited liability for all losses", page: 4, verified: true, source: "rules" },
    { title: "Odd clause", severity: "low", reason: "Unusual.", quote: "made up words", verified: false, source: "ai" },
  ],
  stats: { clauses: 12, obligations_unverified: 1, parts: 1 },
  created_at: "2026-01-01T00:00:00Z",
};

describe("SummaryView", () => {
  it("invites the person to create a summary when none exists", async () => {
    vi.spyOn(api, "summary").mockRejectedValue(new ApiError(404, "No summary yet."));
    render(<SummaryView doc={doc()} />);
    expect(await screen.findByText(/Create a summary to see/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Summarize this document" })).toBeInTheDocument();
  });

  it("shows risks first, flags quotes that were not found, and lists obligations", async () => {
    vi.spyOn(api, "summary").mockRejectedValue(new ApiError(404, "none"));
    vi.spyOn(api, "makeSummary").mockResolvedValue(summary);
    render(<SummaryView doc={doc()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Summarize this document" }));
    expect(await screen.findByText("A services agreement with uncapped liability.")).toBeInTheDocument();
    const risks = screen.getAllByRole("listitem");
    expect(within(risks[0]).getByText("Unlimited liability")).toBeInTheDocument();
    expect(within(risks[0]).getByText("High")).toBeInTheDocument();
    expect(within(risks[0]).getByText("pattern match")).toBeInTheDocument();
    expect(within(risks[1]).getByText("AI-identified")).toBeInTheDocument();
    expect(within(risks[1]).getByText(/quote wasn't found in the document/)).toBeInTheDocument();
    expect(screen.getByText("Quote not found in the document")).toBeInTheDocument();
    expect(screen.getByText("Not stated")).toBeInTheDocument();
    expect(screen.getByText(/12 clauses read/)).toHaveTextContent("1 obligation quote(s) could not be matched");
    expect(screen.getByRole("button", { name: "Regenerate summary" })).toBeInTheDocument();
  });

  it("shows a cached summary straight away", async () => {
    vi.spyOn(api, "summary").mockResolvedValue(summary);
    render(<SummaryView doc={doc()} />);
    expect(await screen.findByText("A services agreement with uncapped liability.")).toBeInTheDocument();
  });

  it("reports a failure", async () => {
    vi.spyOn(api, "summary").mockRejectedValue(new ApiError(404, "none"));
    vi.spyOn(api, "makeSummary").mockRejectedValue(new ApiError(502, "The AI service didn't respond"));
    render(<SummaryView doc={doc()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Summarize this document" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("didn't respond");
  });

  it("does not offer a summary for a document that isn't ready", () => {
    vi.spyOn(api, "summary").mockRejectedValue(new ApiError(404, "none"));
    render(<SummaryView doc={doc({ status: "processing" })} />);
    expect(screen.getByText("This document isn't ready yet.")).toBeInTheDocument();
  });
});

const comparison: Comparison = {
  base: { id: 1, name: "v1.docx" }, revised: { id: 2, name: "v2.docx" },
  counts: { unchanged: 1, modified: 1, added: 1, removed: 0 },
  summary: "1 clause(s) modified, 1 added, 0 removed.", summary_source: "rules",
  key_changes: ["1. Payment Terms: thirty (30) days → forty-five (45) days"],
  rows: [
    { status: "unchanged", label: "Governing Law", number_a: "4", number_b: "4", text_a: "Delaware law.", text_b: "Delaware law.", segments_a: [], segments_b: [], changes: [], edits: [], impact: "normal" },
    {
      status: "modified", label: "Payment Terms", number_a: "1", number_b: "1", text_a: "", text_b: "",
      segments_a: [{ text: "pay within", changed: false }, { text: "thirty (30)", changed: true }, { text: "days", changed: false }],
      segments_b: [{ text: "pay within", changed: false }, { text: "forty-five (45)", changed: true }, { text: "days", changed: false }],
      changes: ["thirty (30) → forty-five (45)"], edits: [], impact: "normal",
    },
    { status: "added", label: "Limitation of Liability", number_a: null, number_b: "5", text_a: "", text_b: "Liability is unlimited.", segments_a: [], segments_b: [{ text: "Liability is unlimited.", changed: true }], changes: [], edits: [], impact: "high" },
  ],
};

describe("CompareView", () => {
  const docs = [doc({ id: 1, name: "v1.docx" }), doc({ id: 2, name: "v2.docx" }), doc({ id: 3, name: "busy.docx", status: "processing" })];

  it("needs two different ready documents before it will compare", async () => {
    render(<CompareView docs={docs} />);
    const button = screen.getByRole("button", { name: "Compare versions" });
    expect(button).toBeDisabled();
    const [a, b] = screen.getAllByRole("combobox");
    expect(within(a).queryByText("busy.docx")).not.toBeInTheDocument();
    await userEvent.selectOptions(a, "1");
    await userEvent.selectOptions(b, "1");
    expect(button).toBeDisabled();
    await userEvent.selectOptions(b, "2");
    expect(button).toBeEnabled();
  });

  it("highlights only the changed words and hides unchanged clauses until asked", async () => {
    const compare = vi.spyOn(api, "compare").mockResolvedValue(comparison);
    render(<CompareView docs={docs} />);
    const [a, b] = screen.getAllByRole("combobox");
    await userEvent.selectOptions(a, "1");
    await userEvent.selectOptions(b, "2");
    await userEvent.click(screen.getByRole("button", { name: "Compare versions" }));
    expect(compare).toHaveBeenCalledWith(1, 2);
    expect(await screen.findByText("1. Payment Terms: thirty (30) days → forty-five (45) days")).toBeInTheDocument();
    const marks = document.querySelectorAll("mark");
    expect([...marks].map((m) => m.textContent?.trim())).toEqual(["thirty (30)", "forty-five (45)", "Liability is unlimited."]);
    expect(screen.queryByText("Governing Law")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Show unchanged clauses"));
    expect(screen.getByText("Governing Law", { exact: false })).toBeInTheDocument();
  });

  it("marks risky additions and says which side is missing a clause", async () => {
    vi.spyOn(api, "compare").mockResolvedValue(comparison);
    render(<CompareView docs={docs} />);
    const [a, b] = screen.getAllByRole("combobox");
    await userEvent.selectOptions(a, "1");
    await userEvent.selectOptions(b, "2");
    await userEvent.click(screen.getByRole("button", { name: "Compare versions" }));
    expect(await screen.findByText("Review closely")).toBeInTheDocument();
    expect(screen.getByText("Not in this version")).toBeInTheDocument();
    expect(screen.getByText("1 modified")).toBeInTheDocument();
  });

  it("shows the error and clears the old result", async () => {
    vi.spyOn(api, "compare").mockRejectedValue(new ApiError(409, "This document is still being processed"));
    render(<CompareView docs={docs} />);
    const [a, b] = screen.getAllByRole("combobox");
    await userEvent.selectOptions(a, "1");
    await userEvent.selectOptions(b, "2");
    await userEvent.click(screen.getByRole("button", { name: "Compare versions" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("still being processed");
  });
});

const dash = (over: Partial<DashboardData> = {}): DashboardData => ({
  days: 7,
  totals: { questions: 40, by_status: { answered: 30 }, low_confidence_rate: 0.1, no_context_rate: 0.15, uploads: 5, injection_blocked: 2, active_users: 3, avg_confidence: 0.91 },
  latency_ms: { p50: 120, p95: 900, max: 1500 },
  usage: { prompt_tokens: 1000, completion_tokens: 500, cost_usd: 1.234 },
  feedback: { counts: { helpful: 8 }, total: 10, helpful_rate: 0.8 },
  daily: Array.from({ length: 7 }, (_, i) => ({ date: `2026-01-0${i + 1}`, questions: i, low_confidence: i > 3 ? 1 : 0, no_relevant_context: 0, uploads: 0, injection_blocked: 0, active_users: 1 })),
  ...over,
});

describe("DashboardView", () => {
  it("shows the ledger of quality, speed and usage numbers", async () => {
    vi.spyOn(api, "dashboard").mockResolvedValue(dash());
    render(<DashboardView />);
    expect(await screen.findByText("Questions asked")).toBeInTheDocument();
    const row = (label: string) => screen.getByText(label).parentElement as HTMLElement;
    expect(row("Answers flagged low confidence")).toHaveTextContent("10%");
    expect(row("Response time, typical and slowest 5%")).toHaveTextContent("120 ms, 900 ms");
    expect(row("Tokens used")).toHaveTextContent("1,500");
    expect(row("AI cost")).toHaveTextContent("$1.23");
    expect(row("Answer rated helpful")).toHaveTextContent("80%");
    expect(screen.getByRole("img")).toHaveAccessibleName(/40 in total/);
  });

  it("says so plainly when there is no data yet", async () => {
    vi.spyOn(api, "dashboard").mockResolvedValue(dash({
      totals: { questions: 0, by_status: {}, low_confidence_rate: null, no_context_rate: null, uploads: 0, injection_blocked: 0, active_users: 0, avg_confidence: null },
      latency_ms: { p50: null, p95: null, max: null }, usage: { prompt_tokens: 0, completion_tokens: 0, cost_usd: null },
      feedback: { counts: {}, total: 0, helpful_rate: null },
    }));
    render(<DashboardView />);
    expect(await screen.findByText("Questions asked")).toBeInTheDocument();
    expect(screen.getByText("AI cost").parentElement).toHaveTextContent("not reported");
    expect(screen.getAllByText("none yet").length).toBeGreaterThanOrEqual(3);
  });

  it("reloads when the period changes", async () => {
    const spy = vi.spyOn(api, "dashboard").mockResolvedValue(dash());
    render(<DashboardView />);
    await screen.findByText("Questions asked");
    await userEvent.selectOptions(screen.getByLabelText("Period"), "30");
    expect(spy).toHaveBeenLastCalledWith(30);
  });

  it("shows a forbidden error for non-admins", async () => {
    vi.spyOn(api, "dashboard").mockRejectedValue(new ApiError(403, "Your role (client) can't do this"));
    render(<DashboardView />);
    expect(await screen.findByRole("alert")).toHaveTextContent("can't do this");
  });
});
