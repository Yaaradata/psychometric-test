"use client";
import { Distress } from "./Distress";
import { resumeAfterDistress, type DistressChoice } from "@/lib/distress-api";
import { pathFor } from "@/lib/distress-route";
import { goTo } from "@/lib/nav";
import type { SessionView } from "@/lib/paused";

type Props = {
  view: SessionView;
  /** Called with the next view after the student continues; default: go to that state's page. */
  onView?: (next: SessionView) => void;
  /** Injected in tests; defaults to POST /api/sessions/me/distress/resume. */
  resume?: (choice: DistressChoice, clientSeq: number) => Promise<SessionView>;
};

/** S10 wired to the API: the resume call carries the next client_seq after the server's last applied one. */
export function DistressScreen({ view, onView, resume = resumeAfterDistress }: Props) {
  const go = onView ?? ((next: SessionView) => goTo(pathFor(next)));
  return <Distress view={view} resume={(c) => resume(c, (view.last_seq ?? 0) + 1)} onView={go} />;
}
