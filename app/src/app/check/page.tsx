"use client";
import { useMemo } from "react";
import { CheckAnswers } from "@/components/CheckAnswers";
import { SessionGate } from "@/components/SessionGate";
import { goTo } from "@/lib/nav";
import { createConfirmApi } from "@/lib/confirm-api";
import type { SessionView } from "@/lib/paused";

function Check({ view }: { view: SessionView }) {
  const api = useMemo(() => createConfirmApi(view.last_seq ?? 0), [view]);
  return <CheckAnswers step={view.step} api={api} onNext={() => goTo("/quiz")} />;
}

export default function Page() {
  return <SessionGate>{(view) => <Check view={view} />}</SessionGate>;
}
