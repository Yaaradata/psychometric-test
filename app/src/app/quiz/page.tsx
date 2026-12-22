"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo } from "react";
import { QuizFlow } from "@/components/QuizFlow";
import { realQuizApi } from "@/lib/quiz-client";
import { createQuizFake } from "@/mocks/quiz-fake";

function QuizPage() {
  const fake = useSearchParams().get("fake") === "1";
  const api = useMemo(() => (fake ? createQuizFake() : realQuizApi), [fake]);
  return <QuizFlow api={api} />;
}

export default function Page() {
  return (
    <Suspense>
      <QuizPage />
    </Suspense>
  );
}
