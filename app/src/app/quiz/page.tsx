"use client";
import { QuizFlow } from "@/components/QuizFlow";
import { SessionGate } from "@/components/SessionGate";
import { realQuizApi } from "@/lib/quiz-client";
import { pathFor } from "@/lib/distress-route";
import { goTo } from "@/lib/nav";

/** SessionGate shows S10 first if the session is paused for distress. */
export default function Page() {
  return <SessionGate>{(view) => <QuizFlow api={realQuizApi} start={view} onDone={(v) => goTo(pathFor(v))} />}</SessionGate>;
}
