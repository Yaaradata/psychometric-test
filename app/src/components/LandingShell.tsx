"use client";
import { useState } from "react";
import { strings } from "@/lib/strings";
import { getApi, type SessionView } from "@/lib/session-api";
import { clearDevice } from "@/lib/clear-device";
import { Landing } from "./Landing";
import { ResumeCode } from "./ResumeCode";
import { WelcomeBack } from "./WelcomeBack";

type Screen = { name: "landing" } | { name: "resume" } | { name: "expired" } | { name: "welcome"; view: SessionView } | { name: "started" } | { name: "continued" };

/** Entry flow S1 → S2 → S11. Landing never opens a session by itself (C4). */
export function LandingShell() {
  const [screen, setScreen] = useState<Screen>({ name: "landing" });
  const go = (name: "landing" | "resume") => setScreen(name === "landing" ? { name: "landing" } : { name: "resume" });

  async function startFresh() {
    try {
      await (await getApi()).forgetMySession();
      await clearDevice();
    } finally {
      go("landing");
    }
  }

  return (
    <>
      <a className="skiplink" href="#main">
        {strings.a11y.skipToContent}
      </a>
      {screen.name === "landing" && <Landing onHaveCode={() => go("resume")} onStarted={() => setScreen({ name: "started" })} />}
      {screen.name === "resume" && (
        <ResumeCode onBack={() => go("landing")} onResumed={(view) => setScreen({ name: "welcome", view })} onExpired={() => setScreen({ name: "expired" })} />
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
      {screen.name === "welcome" && <WelcomeBack view={screen.view} onContinue={() => setScreen({ name: "continued" })} onStartFresh={startFresh} />}
      {(screen.name === "started" || screen.name === "continued") && <main id="main" data-testid={screen.name} />}
    </>
  );
}
