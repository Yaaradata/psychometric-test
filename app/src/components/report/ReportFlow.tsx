"use client";
import { useCallback, useEffect, useState } from "react";
import { DistressScreen } from "@/components/DistressScreen";
import { ApiError } from "@/lib/paused";
import { isDistress } from "@/lib/distress-route";
import type { Report, ReportApi, SessionView } from "@/lib/report-api";
import { strings } from "@/lib/strings";
import { ReportView } from "./ReportView";

/** The server answers the build call in at most 35 s (contract); after that we show the saved report or the error. */
export const BUILD_WAIT_MS = 35_000;

/** The session step screen is not on main yet: keep the view for the student flow entry and go there. */
export const NUDGE_VIEW_KEY = "career.nudgeView";
function goToStep(view: SessionView) {
  sessionStorage.setItem(NUDGE_VIEW_KEY, JSON.stringify(view));
  window.location.assign("/");
}

/** S8 "Making your pathway" then S9. The API returns the AI report or the template; either way the report opens. */
export function ReportFlow({ api, onNudge = goToStep }: { api: ReportApi; onNudge?: (view: SessionView) => void }) {
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);
  const [paused, setPaused] = useState<SessionView | null>(null);
  const pausedView = (e: unknown) => (e instanceof ApiError && e.body.error.code === "SESSION_PAUSED" ? (e.body.error.details?.view as SessionView | undefined) : undefined);
  const load = useCallback(async () => {
    setFailed(false);
    let id: ReturnType<typeof setTimeout> | undefined;
    const timer = new Promise<never>((_, rej) => { id = setTimeout(() => rej(new Error("timeout")), BUILD_WAIT_MS); });
    try {
      setReport(await Promise.race([api.build(), timer]));
    } catch (e) {
      const pv = pausedView(e);
      if (pv) { setPaused(pv); return; }
      try { setReport(await api.get()); } catch (e2) { const v = pausedView(e2); if (v) setPaused(v); else setFailed(true); }
    } finally {
      clearTimeout(id);
    }
  }, [api]);
  useEffect(() => { void load(); }, [load]);

  // The nudge call (or the report call) can answer with the S10 view: show it instead of routing on.
  const nudge = (v: SessionView) => (isDistress(v) ? setPaused(v) : onNudge(v));
  const nudgeApi: ReportApi = { ...api, nudge: async () => { try { return await api.nudge(); } catch (e) { const v = pausedView(e); if (v) return v; throw e; } } };
  if (paused) return <DistressScreen view={paused} />;
  if (report) return <ReportView report={report} api={nudgeApi} onNudge={nudge} />;
  const t = strings.building;
  return (
    <main id="main" className="wrap narrow">
      <h1 className="headline">{t.title}</h1>
      <p className="lead">{failed ? strings.report.loadFailed : t.lead}</p>
      {failed ? (
        <button type="button" className="btn" onClick={() => void load()}>{strings.report.retry}</button>
      ) : (
        <div className="dots" role="status" aria-label={t.loading}><i /><i /><i /></div>
      )}
    </main>
  );
}
