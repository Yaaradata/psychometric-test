"use client";
import { useCallback, useEffect, useState } from "react";
import type { Report, ReportApi } from "@/lib/report-api";
import { strings } from "@/lib/strings";
import { ReportView } from "./ReportView";

/** Longest the student waits on S8 before we stop and show the saved report or the error (FR-44: 30 s). */
export const BUILD_LIMIT_MS = 30_000;

/** S8 "Making your pathway" then S9. The API returns the AI report or the template; either way the report opens. */
export function ReportFlow({ api }: { api: ReportApi }) {
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    setFailed(false);
    const timer = new Promise<never>((_, rej) => setTimeout(() => rej(new Error("timeout")), BUILD_LIMIT_MS + 5_000));
    try {
      setReport(await Promise.race([api.build(), timer]));
    } catch {
      try { setReport(await api.get()); } catch { setFailed(true); }
    }
  }, [api]);
  useEffect(() => { void load(); }, [load]);
  const refresh = async () => { try { setReport(await api.get()); } catch { setFailed(true); } };

  if (report) return <ReportView report={report} api={api} onNudge={refresh} />;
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
