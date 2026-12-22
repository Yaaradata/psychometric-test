"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { strings } from "@/lib/strings";
import { useSession } from "@/lib/use-session";
import type { SessionView } from "@/lib/paused";
import { isDistress } from "@/lib/distress-route";
import { DistressScreen } from "./DistressScreen";

/** Loads the current session and hands it to the screen; 401/410 sends the student back to the start.
 * A session paused for distress always shows S10 first, whatever page was opened (C3). */
export function SessionGate({ children }: { children: (view: SessionView) => ReactNode }) {
  const s = useSession();
  if (s.status === "ready") return isDistress(s.view) ? <DistressScreen view={s.view} /> : <>{children(s.view)}</>;
  return (
    <main id="main" className="wrap">
      {s.status === "loading" ? null : (
        <p>
          {s.status === "gone" ? strings.chat.expired : strings.chat.sendFailed} <Link href="/">{strings.chat.restart}</Link>
        </p>
      )}
    </main>
  );
}
