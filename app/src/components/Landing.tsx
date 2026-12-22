"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import { getApi } from "@/lib/session-api";
import { HowItWorks } from "./HowItWorks";
import { ReportPreview } from "./ReportPreview";
import { NewStudent } from "./NewStudent";

type Props = { onHaveCode: () => void; onStarted: (resumeCode: string) => void };

/** S1. Rendering this opens no session (C4); only tapping Start does. */
export function Landing({ onHaveCode, onStarted }: Props) {
  const t = strings.landing;
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    setError(false);
    try {
      const created = await (await getApi()).createSession();
      onStarted(created.resume_code);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main">
      <section className="wrap hero">
        <p className="kicker">{t.kicker}</p>
        <h1 className="display">{t.title}</h1>
        <p className="lead">{t.lead}</p>
        <div className="actions">
          <button type="button" className="btn" onClick={start} disabled={busy}>
            {t.start}
          </button>
          <button type="button" className="btn ghost" onClick={onHaveCode}>
            {t.haveCode}
          </button>
        </div>
        <div role="alert">{error && <p className="note">{t.startError}</p>}</div>
        <p className="caption" id="notice">
          {t.notice}
        </p>
      </section>
      <HowItWorks />
      <ReportPreview />
      <div className="wrap band">
        <NewStudent onCleared={() => undefined} />
      </div>
    </main>
  );
}
