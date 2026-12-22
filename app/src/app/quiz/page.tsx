"use client";
import { QuizFlow } from "@/components/QuizFlow";
import { realQuizApi } from "@/lib/quiz-client";

export default function Page() {
  return <QuizFlow api={realQuizApi} />;
}
