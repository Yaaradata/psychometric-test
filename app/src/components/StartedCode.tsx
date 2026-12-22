"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";

type Props = { code: string; onContinue: () => void };

/** Shown once after Start: the resume code with a Copy button. The code lives only in this component's props. */
export function StartedCode({ code, onContinue }: Props) {
  const t = strings.started;
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
  }

  return (
    <main id="main" className="wrap narrow">
      <h1 className="headline">{t.heading}</h1>
      <p className="lead">{t.lead}</p>
      <div className="stack">
        <p className="caption" id="resume-code-label">
          {t.codeLabel}
        </p>
        <p className="codeinput" aria-labelledby="resume-code-label" data-testid="resume-code">
          <strong>{code}</strong>
        </p>
        <button type="button" className="btn ghost" onClick={copy}>
          {t.copy}
        </button>
        <div role="status" aria-live="polite">
          {status === "copied" && <p className="note">{t.copied}</p>}
          {status === "failed" && <p className="note">{t.copyFailed}</p>}
        </div>
        <button type="button" className="btn" onClick={onContinue}>
          {t.continue}
        </button>
      </div>
    </main>
  );
}
