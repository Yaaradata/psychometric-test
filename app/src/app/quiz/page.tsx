"use client";
import { QuizFlow } from "@/components/QuizFlow";
import { SessionGate } from "@/components/SessionGate";
import { realQuizApi } from "@/lib/quiz-client";

/** SessionGate shows S10 first if the session is paused for distress. */
export default function Page() {
  return <SessionGate>{() => <QuizFlow api={realQuizApi} />}</SessionGate>;
}
