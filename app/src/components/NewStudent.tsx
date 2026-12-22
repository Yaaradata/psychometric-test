"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import { getApi } from "@/lib/session-api";
import { clearDevice } from "@/lib/clear-device";

/** New student on a shared device: confirm, revoke server-side, then wipe local storage (FR-05, C4). */
export function NewStudent({ onCleared }: { onCleared: () => void }) {
  const t = strings.newStudent;
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(false);

  async function confirm() {
    try {
      await (await getApi()).forgetMySession();
      await clearDevice();
      setAsking(false);
      onCleared();
    } catch {
      setError(true);
    }
  }

  if (!asking) {
    return (
      <button type="button" className="btn ghost" onClick={() => setAsking(true)}>
        {t.button}
      </button>
    );
  }
  return (
    <div role="alertdialog" aria-label={t.button} className="tile">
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
