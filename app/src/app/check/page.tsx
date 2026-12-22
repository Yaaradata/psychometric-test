"use client";
import { useMemo, useState } from "react";
import { CheckAnswers } from "@/components/CheckAnswers";
import { DistressScreen } from "@/components/DistressScreen";
import { SessionGate } from "@/components/SessionGate";
import { createConfirmApi } from "@/lib/confirm-api";
import type { SessionView } from "@/lib/paused";
import { isDistress } from "@/lib/distress-route";

function Check({ view }: { view: SessionView }) {
  // A distress answer from any confirm call (200 with a distress step, or 409 SESSION_PAUSED) replaces S4 with S10.
  const [paused, setPaused] = useState<SessionView | null>(null);
  const api = useMemo(() => createConfirmApi(view.last_seq ?? 0, (v) => { if (isDistress(v)) setPaused(v); }), [view]);
  if (paused) return <DistressScreen view={paused} />;
  return <CheckAnswers step={view.step} api={api} onNext={(step) => { if (step.kind !== "distress") window.location.assign("/quiz"); }} />;
}

export default function Page() {
  return <SessionGate>{(view) => <Check view={view} />}</SessionGate>;
}
