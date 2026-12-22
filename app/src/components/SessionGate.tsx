"use client";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { strings } from "@/lib/strings";
import { useSession } from "@/lib/use-session";
import type { SessionView } from "@/lib/paused";
import { isDistress, pathFor } from "@/lib/distress-route";
import { clearDevice } from "@/lib/clear-device";
import { ApiError, getApi } from "@/lib/session-api";
import { goTo, takeInAppFlag } from "@/lib/nav";
import { DistressScreen } from "./DistressScreen";
import { WelcomeBack } from "./WelcomeBack";

type Props = {
  children: (view: SessionView) => ReactNode;
  /** Injected in tests; defaults to a full page move that keeps the in-app flag. */
  navigate?: (path: string) => void;
  /** Injected in tests; defaults to the one-shot flag set by goTo. */
  inApp?: () => boolean;
};

/** Loads the current session and hands it to the screen; 401/410 sends the student back to the start.
 * A session paused for distress always shows S10 first, whatever page was opened (C3).
 * GET /me answers "welcome back" on every load: after an in-app move it continues at once, on a real
 * return the student taps Continue (S11, FR-06). If the session belongs on another page, it goes there. */
export function SessionGate({ children, navigate = goTo, inApp = takeInAppFlag }: Props) {
  const s = useSession();
  const [view, setView] = useState<SessionView | null>(null);
  const [ask, setAsk] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  const started = useRef(false);

  async function continueNow(v: SessionView) {
    setError(null);
    try {
      const next = (await (await getApi()).continueSession((v.last_seq ?? 0) + 1)) as SessionView;
      const here = window.location.pathname;
      const want = pathFor(next);
      if (!isDistress(next) && want !== here) return navigate(want);
      setView(next);
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (status === 401 || status === 410) return setGone(true);
      setAsk(true);
      setError(strings.welcomeBack.continueError);
    }
  }

  useEffect(() => {
    if (s.status !== "ready" || started.current) return;
    started.current = true;
    if (s.view.step.kind !== "welcome_back") return setView(s.view);
    if (inApp()) void continueNow(s.view);
    else setAsk(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s]);

  async function startFresh() {
    setError(null);
    try {
      await (await getApi()).forgetMySession();
      await clearDevice();
    } catch {
      return setError(strings.welcomeBack.startFreshError);
    }
    window.location.assign("/");
  }

  if (s.status === "ready" && isDistress(view ?? s.view)) return <DistressScreen view={view ?? s.view} />;
  if (view && !gone) return <>{children(view)}</>;
  if (s.status === "ready" && ask && !gone)
    return <WelcomeBack view={s.view} error={error} onContinue={() => void continueNow(s.view)} onStartFresh={startFresh} />;
  const failed = gone || s.status === "gone" ? "gone" : s.status === "error" ? "error" : null;
  return (
    <main id="main" className="wrap">
      {failed && (
        <p>
          {failed === "gone" ? strings.chat.expired : strings.chat.sendFailed} <Link href="/">{strings.chat.restart}</Link>
        </p>
      )}
    </main>
  );
}
