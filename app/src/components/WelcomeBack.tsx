"use client";
import { strings } from "@/lib/strings";
import { fmt } from "@/lib/fmt";
import type { SessionView } from "@/lib/session-api";

/** "You were on question n" only makes sense while the student is still in the chat. */
const CHAT_STATES: string[] = ["NEW", "STAGE", "CLARITY_BEFORE", "CONVERSATION"];

type Props = { view: SessionView; onContinue: () => void; onStartFresh: () => void; error?: string | null };

/** S11. Nothing continues by itself: the student must tap Continue or Start fresh. */
export function WelcomeBack({ view, onContinue, onStartFresh, error }: Props) {
  const t = strings.welcomeBack;
  const p = view.progress;
  const where =
    view.state === "QUIZ" && p.quiz_total
      ? fmt(t.atQuiz, { done: (p.quiz_done ?? 0) + 1, total: p.quiz_total })
      : p.questions_used > 0 && CHAT_STATES.includes(view.state)
        ? fmt(t.atChat, { used: p.questions_used, max: p.max_questions })
        : null;
  return (
    <main id="main" className="wrap narrow">
      <h1 className="headline">{t.heading}</h1>
      <p className="lead">{where ? `${t.saved} ${where}` : t.generic}</p>
      <div className="stack">
        <button type="button" className="btn" onClick={onContinue}>
          {t.continue}
        </button>
        <button type="button" className="btn ghost" onClick={onStartFresh}>
          {t.startFresh}
        </button>
        <div role="alert">{error && <p className="note">{error}</p>}</div>
      </div>
    </main>
  );
}
