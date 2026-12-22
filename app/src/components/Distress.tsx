"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import type { SessionView } from "@/lib/paused";
import type { DistressChoice } from "@/lib/distress-api";

type Props = {
  view: SessionView;
  /** Sends the student's tap to POST /distress/resume; returns the next view. */
  resume: (choice: DistressChoice) => Promise<SessionView>;
  /** Called with the next view when the student continues. */
  onView: (view: SessionView) => void;
};

/** S10 Distress. Message and helpline come from the KB via the session view. No presenter/demo controls. */
export function Distress({ view, resume, onView }: Props) {
  const t = strings.distress;
  const d = view.step.distress;
  const level = d?.level ?? "stress";
  const [picked, setPicked] = useState<number | null>(null);
  const [saved, setSaved] = useState(false);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  async function go(choice: DistressChoice) {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try {
      const next = await resume(choice);
      if (choice === "later") setSaved(true);
      else onView(next);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  if (saved) {
    return (
      <main id="main" className="distress">
        <h1 className="headline">{t.savedHeadline}</h1>
        <p className="lead">{t.savedBody}</p>
      </main>
    );
  }

  // Self-harm: only what the server offers; "Continue later" is the default and only guaranteed choice.
  const choices: DistressChoice[] = level === "self_harm" ? (d?.choices?.length ? d.choices : ["later"]) : ["later"];
  const label: Record<DistressChoice, string> = { continue: t.continue, start_fresh: t.startFresh, later: t.later };

  return (
    <main id="main" className="distress" aria-label={t.label}>
      <h1 className="headline">{t.headline}</h1>
      <p className="lead">{d?.message}</p>
      <div className="tile">
        {d?.helpline_block ? <b>{d.helpline_block}</b> : null}
        <p>{t.trust}</p>
      </div>
      <p className="caption">{t.cannotContact}</p>
      <p className="caption">{t.cannotCounsel}</p>
      {level === "stress" ? (
        <>
          <p>
            <b>{t.stressQuestion}</b>
          </p>
          <div className="opts">
            {t.levels.map((l, i) => (
              <button key={l} type="button" className="chip" aria-pressed={picked === i} disabled={picked !== null} onClick={() => setPicked(i)}>
                {l}
              </button>
            ))}
          </div>
          {picked !== null && picked < 2 ? (
            <div className="stack">
              <button type="button" className="btn" disabled={busy} onClick={() => go("continue")}>
                {t.okContinue}
              </button>
            </div>
          ) : null}
        </>
      ) : null}
      <div className="stack">
        {choices.map((c) => (
          <button key={c} type="button" disabled={busy} className={c === "later" && level === "stress" ? "btn ghost" : "btn"} onClick={() => go(c)}>
            {c === "later" ? t.later : label[c]}
          </button>
        ))}
      </div>
      {failed ? <p role="alert" className="caption">{t.error}</p> : null}
    </main>
  );
}
