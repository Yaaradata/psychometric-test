"use client";
import { useEffect, useRef } from "react";
import { strings } from "@/lib/strings";

/** Reminder only: the API returns the last two characters of the code, never the whole code. */
export function CodeDialog({ hint, open, onClose }: { hint?: string; open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      if (d.showModal) d.showModal();
      else d.setAttribute("open", "");
    }
    if (!open && d.open) {
      if (d.close) d.close();
      else d.removeAttribute("open");
    }
  }, [open]);
  const t = strings.report;
  return (
    <dialog ref={ref} aria-labelledby="codeh" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}>
      <h2 id="codeh" className="headline">{t.codeTitle}</h2>
      {hint ? <p className="codebig">{t.codeEnds} <span className="mono">{hint}</span></p> : null}
      <p>{t.codeHint}</p>
      <button type="button" className="btn" onClick={onClose}>{t.close}</button>
    </dialog>
  );
}
