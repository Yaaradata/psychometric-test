"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { strings } from "@/lib/strings";
import { useSession } from "@/lib/use-session";
import type { SessionView } from "@/lib/paused";

/** Loads the current session and hands it to the screen; 401/410 sends the student back to the start. */
export function SessionGate({ children }: { children: (view: SessionView) => ReactNode }) {
  const s = useSession();
  if (s.status === "ready") return <>{children(s.view)}</>;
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
