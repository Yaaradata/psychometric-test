"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi, Metrics } from "./api";
import { errorText } from "./errors";

const SCALARS = ["sessions_started", "finish_rate", "distress_stops", "time_taken_median_s", "time_taken_p80_s", "sounds_like_you_mean", "clarity_rise_mean", "clarity_rise_share", "ai_pass_rate", "sessions_without_fallback_share", "determinism_replay_ok_share", "template_reports", "unmatched_ideas", "missing_degrees", "ai_calls_last_hour", "ai_tokens_last_hour"] as const;

export function MetricsView({ api }: { api: AdminApi }) {
  const [m, setM] = useState<Metrics | null>(null);
  const [error, setError] = useState("");
  const [range, setRange] = useState({ from: "", to: "" });
  const [applied, setApplied] = useState(range);

  useEffect(() => {
    setM(null);
    api.getMetrics({ from: applied.from || undefined, to: applied.to || undefined }).then((r) => { setM(r); setError(""); }, (e) => setError(errorText(e)));
  }, [api, applied]);

  return (
    <section aria-labelledby="me-h">
      <h2 id="me-h">{a.metrics.heading}</h2>
      <p className="note">{a.metrics.lead}</p>
      <form onSubmit={(e) => { e.preventDefault(); setApplied(range); }} className="row">
        <label>{a.metrics.from}<input type="date" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} /></label>
        <label>{a.metrics.to}<input type="date" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} /></label>
        <button type="submit" className="btn ghost">{a.metrics.apply}</button>
      </form>
      {error && <p role="alert" className="admin-error">{error}</p>}
      {!m && !error && <p>{a.common.loading}</p>}
      {m && (
        <>
          <p role="status">{m.ai_breaker_open ? a.metrics.breakerOpen : a.metrics.breakerOk}</p>
          <dl>
            {SCALARS.filter((k) => m[k] !== undefined).map((k) => <div key={k}><dt>{a.metrics.items[k]}</dt><dd>{m[k]}</dd></div>)}
          </dl>
          <h3>{a.metrics.fallbacks}</h3>
          {Object.keys(m.fallback_counts ?? {}).length === 0 ? <p>{a.metrics.none}</p> : (
            <dl>{Object.entries(m.fallback_counts!).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          )}
          <h3>{a.metrics.security}</h3>
          {(m.security_events ?? []).length === 0 ? <p>{a.metrics.none}</p> : (
            <ul>{m.security_events!.map((s, i) => <li key={i}>{a.metrics.kinds[s.kind]} · {s.at}{s.count ? ` · ${s.count}` : ""}</li>)}</ul>
          )}
        </>
      )}
    </section>
  );
}
