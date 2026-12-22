"use client";
import { useEffect, useState } from "react";
import { strings } from "@/lib/strings";
import { ApiError, getApi, type SessionView } from "@/lib/session-api";
import { clearDevice } from "@/lib/clear-device";
import { pathFor } from "@/lib/distress-route";
import { goTo } from "@/lib/nav";
import { Landing } from "./Landing";
import { ResumeCode } from "./ResumeCode";
import { StartedCode } from "./StartedCode";
import { WelcomeBack } from "./WelcomeBack";

type Screen = { name: "landing" } | { name: "resume" } | { name: "expired" } | { name: "welcome"; view: SessionView } | { name: "started"; code: string } | { name: "started-go" } | { name: "continued"; view: SessionView };

/** Entry flow S1 → S2 → S11. Landing never opens a session by itself (C4). */
export function LandingShell({ navigate = goTo }: { navigate?: (path: string) => void } = {}) {
  const [screen, setScreen] = useState<Screen>({ name: "landing" });

  // After Start or Continue the student moves on to the page for the session's state.
  useEffect(() => {
    if (screen.name === "started-go") navigate("/chat");
    else if (screen.name === "continued") navigate(pathFor(screen.view));
  }, [screen, navigate]);
  const go = (name: "landing" | "resume") => setScreen(name === "landing" ? { name: "landing" } : { name: "resume" });

  const [wbError, setWbError] = useState<string | null>(null);

  async function startFresh() {
    setWbError(null);
    try {
      await (await getApi()).forgetMySession();
      await clearDevice();
    } catch {
      return setWbError(strings.welcomeBack.startFreshError);
    }
    go("landing");
  }

  /** Only runs on the student's tap (FR-06). 410 → expired screen; 401/409 → message, stay on S11. */
  async function continueSession(view: SessionView) {
    setWbError(null);
    try {
      const next = await (await getApi()).continueSession((view.last_seq ?? 0) + 1);
      setScreen({ name: "continued", view: next });
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      if (status === 410) setScreen({ name: "expired" });
      else setWbError(status === 401 ? strings.welcomeBack.sessionGone : strings.welcomeBack.continueError);
    }
  }

  return (
    <>
      <a className="skiplink" href="#main">
        {strings.a11y.skipToContent}
      </a>
      {screen.name === "landing" && <Landing onHaveCode={() => go("resume")} onStarted={(code) => setScreen({ name: "started", code })} />}
      {screen.name === "resume" && (
        <ResumeCode onBack={() => go("landing")} onResumed={(view) => (setWbError(null), setScreen({ name: "welcome", view }))} onExpired={() => setScreen({ name: "expired" })} />
      )}
      {screen.name === "expired" && (
        <main id="main" className="wrap narrow">
          <h1 className="headline">{strings.expired.heading}</h1>
          <p className="lead">{strings.expired.text}</p>
          <button type="button" className="btn" onClick={() => go("landing")}>
            {strings.expired.startFresh}
          </button>
        </main>
      )}
      {screen.name === "welcome" && <WelcomeBack view={screen.view} error={wbError} onContinue={() => continueSession(screen.view)} onStartFresh={startFresh} />}
      {screen.name === "started" && <StartedCode code={screen.code} onContinue={() => setScreen({ name: "started-go" })} />}
      {(screen.name === "started-go" || screen.name === "continued") && <main id="main" data-testid={screen.name} />}
    </>
  );
}
