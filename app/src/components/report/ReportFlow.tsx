"use client";
import { useCallback, useEffect, useState } from "react";
import type { Report, ReportApi, SessionView } from "@/lib/report-api";
import { strings } from "@/lib/strings";
import { ReportView } from "./ReportView";
import { pathFor } from "@/lib/distress-route";
import { goTo } from "@/lib/nav";

/** The server answers the build call in at most 35 s (contract); after that we show the saved report or the error. */
export const BUILD_WAIT_MS = 35_000;

/** The extra tap steps run in the chat screen; the view is kept for reference and the page for its state opens. */
export const NUDGE_VIEW_KEY = "career.nudgeView";
function goToStep(view: SessionView) {
  sessionStorage.setItem(NUDGE_VIEW_KEY, JSON.stringify(view));
  goTo(pathFor(view));
}

/** S8 "Making your pathway" then S9. The API returns the AI report or the template; either way the report opens. */
export function ReportFlow({ api, onNudge = goToStep }: { api: ReportApi; onNudge?: (view: SessionView) => void }) {
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    setFailed(false);
    let id: ReturnType<typeof setTimeout> | undefined;
    const timer = new Promise<never>((_, rej) => { id = setTimeout(() => rej(new Error("timeout")), BUILD_WAIT_MS); });
    try {
      setReport(await Promise.race([api.build(), timer]));
    } catch {
      try { setReport(await api.get()); } catch { setFailed(true); }
    } finally {
      clearTimeout(id);
    }
  }, [api]);
  useEffect(() => { void load(); }, [load]);

  if (report) return <ReportView report={report} api={api} onNudge={onNudge} />;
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
