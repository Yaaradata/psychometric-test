"use client";
import { useEffect, useRef, useState } from "react";
import { strings } from "@/lib/strings";
import { getApi } from "@/lib/session-api";
import { clearDevice } from "@/lib/clear-device";

/** New student on a shared device: confirm, revoke server-side, then wipe local storage (FR-05, C4). */
export function NewStudent({ onCleared }: { onCleared: () => void }) {
  const t = strings.newStudent;
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(false);
  const [done, setDone] = useState(false);
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (asking) dialog.current?.focus();
  }, [asking]);

  async function confirm() {
    try {
      await (await getApi()).forgetMySession();
      await clearDevice();
      setError(false);
      setDone(true);
      setAsking(false);
      onCleared();
    } catch {
      setError(true);
    }
  }

  if (!asking) {
    return (
      <>
        <button
          type="button"
          className="btn ghost"
          onClick={() => {
            setDone(false);
            setAsking(true);
          }}
        >
          {t.button}
        </button>
        <p role="status">{done ? t.done : ""}</p>
      </>
    );
  }
  return (
    <div role="alertdialog" aria-label={t.button} className="tile" ref={dialog} tabIndex={-1}>
      <p>{t.confirm}</p>
      {error && <p role="alert">{t.error}</p>}
      <div className="actions">
        <button type="button" className="btn" onClick={confirm}>
          {t.yes}
        </button>
        <button type="button" className="btn ghost" onClick={() => setAsking(false)}>
          {t.no}
        </button>
      </div>
    </div>
  );
}
