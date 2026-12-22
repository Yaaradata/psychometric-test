"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import { ApiError, getApi, type SessionView } from "@/lib/session-api";
import { checkCode, normalizeCode } from "@/lib/resume-code";

type Props = { onBack: () => void; onResumed: (v: SessionView) => void; onExpired: () => void };

/** S2. Checks the code shape locally, then asks the API. Wrong codes count toward the server lockout. */
export function ResumeCode({ onBack, onResumed, onExpired }: Props) {
  const t = strings.resume;
  const [value, setValue] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const code = normalizeCode(value);
    const local = checkCode(code);
    if (local !== "ok") return setMessage(t[local]);
    setBusy(true);
    try {
      onResumed(await (await getApi()).resumeSession(code));
    } catch (err) {
      const c = err instanceof ApiError ? err.code : "NETWORK";
      if (c === "SESSION_EXPIRED") onExpired();
      else setMessage(c === "RESUME_LOCKED" ? t.locked : c === "INVALID_CODE" ? t.notFound : c === "VALIDATION_ERROR" ? t.badChars : t.network);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main" className="wrap narrow">
      <button type="button" className="btn ghost" onClick={onBack}>
        {t.back}
      </button>
      <h1 className="headline">{t.heading}</h1>
      <p className="lead">{t.lead}</p>
      <form onSubmit={submit} noValidate className="stack">
        <input
          className="codeinput"
          type="text"
          maxLength={12}
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          aria-label={t.inputLabel}
          placeholder={t.placeholder}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <button type="submit" className="btn" disabled={busy}>
          {t.submit}
        </button>
        <div role="alert">{message && <p className="note">{message}</p>}</div>
      </form>
    </main>
  );
}
