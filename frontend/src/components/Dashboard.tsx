import { useEffect, useState } from "react";
import { DashboardData, api } from "../api";

const pct = (v: number | null) => (v === null ? "none yet" : `${Math.round(v * 100)}%`);
const num = (v: number | null) => (v === null ? "none yet" : v.toLocaleString());

export function DashboardView() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api.dashboard(days).then((d) => live && setData(d)).catch((e: Error) => live && setError(e.message));
    return () => { live = false; };
  }, [days]);

  if (error) return <p role="alert" className="error banner">{error}</p>;
  if (!data) return <p className="empty big">Loading…</p>;
  const t = data.totals;
  const max = Math.max(1, ...data.daily.map((d) => d.questions));
  const W = 620, H = 150, gap = 6;
  const bw = (W - gap * (data.daily.length - 1)) / data.daily.length;

  return (
    <div className="thread dash">
      <div className="actions">
        <label>Period
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </label>
      </div>

      <section>
        <h3>Questions per day</h3>
        <svg viewBox={`0 0 ${W} ${H + 22}`} role="img" aria-label={`Questions per day over the last ${data.days} days. ${t.questions} in total.`} className="bars">
          {data.daily.map((d, i) => {
            const h = (d.questions / max) * H;
            const flagged = ((d.low_confidence + d.no_relevant_context) / max) * H;
            const x = i * (bw + gap);
            return (
              <g key={d.date}>
                <title>{`${d.date}: ${d.questions} questions, ${d.low_confidence} low confidence, ${d.no_relevant_context} with nothing relevant found`}</title>
                <rect x={x} y={H - h} width={bw} height={h} className="bar" />
                <rect x={x} y={H - flagged} width={bw} height={flagged} className="bar flagged" />
                {(data.daily.length <= 14 || i % Math.ceil(data.daily.length / 10) === 0) && (
                  <text x={x + bw / 2} y={H + 16} textAnchor="middle" className="tick">{d.date.slice(5)}</text>
                )}
              </g>
            );
          })}
        </svg>
        <p className="legend"><span className="key" /> answered <span className="key flagged" /> low confidence or nothing relevant found</p>
      </section>

      <dl className="ledger">
        <div><dt>Questions asked</dt><dd>{t.questions}</dd></div>
        <div><dt>Answers flagged low confidence</dt><dd>{pct(t.low_confidence_rate)}</dd></div>
        <div><dt>Questions with nothing relevant found</dt><dd>{pct(t.no_context_rate)}</dd></div>
        <div><dt>Average confidence</dt><dd>{pct(t.avg_confidence)}</dd></div>
        <div><dt>Answer rated helpful</dt><dd>{pct(data.feedback.helpful_rate)} <small>of {data.feedback.total} rated</small></dd></div>
        <div><dt>Response time, typical and slowest 5%</dt><dd>{data.latency_ms.p50 === null ? "none yet" : `${data.latency_ms.p50} ms, ${data.latency_ms.p95} ms`}</dd></div>
        <div><dt>Documents uploaded</dt><dd>{t.uploads}</dd></div>
        <div><dt>People active</dt><dd>{t.active_users}</dd></div>
        <div><dt>Questions blocked as injection attempts</dt><dd>{t.injection_blocked}</dd></div>
        <div><dt>Tokens used</dt><dd>{num(data.usage.prompt_tokens + data.usage.completion_tokens)}</dd></div>
        <div><dt>AI cost</dt><dd>{data.usage.cost_usd === null ? "not reported" : `$${data.usage.cost_usd.toFixed(2)}`}</dd></div>
      </dl>
    </div>
  );
}
