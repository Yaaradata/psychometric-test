"use client";
import { useMemo, useState } from "react";
import { CheckAnswers } from "@/components/CheckAnswers";
import { mockApi, mockStep } from "@/mocks/confirm";

/** Wired to the mock until POST /api/sessions/me/confirm is merged (YAA-79). */
export default function Page() {
  const [done, setDone] = useState(false);
  const api = useMemo(() => mockApi(() => setDone(true)), []);
  return done ? <main id="main" className="wrap" /> : <CheckAnswers step={mockStep()} api={api} />;
}
