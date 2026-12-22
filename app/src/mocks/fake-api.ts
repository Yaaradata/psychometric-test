// Fakes for the distress endpoints until the backend routes merge (YAA-80). Imported by tests only.
// To wire the real API: delete this file and pass resumeAfterDistress from lib/distress-api.
import { ApiError, type SessionView } from "@/lib/paused";

export function distressView(level: "stress" | "self_harm", choices?: ("continue" | "start_fresh" | "later")[]): SessionView {
  return {
    state: "PAUSED_DISTRESS",
    mode: "ai",
    step: {
      kind: "distress",
      distress: {
        level,
        message: "It sounds like things feel heavy right now. That is okay, and you are not alone. The career questions can wait.",
        helpline_block: "Want to talk to someone now? Call Tele-MANAS on 14416. It is free and open 24 hours. In an emergency, call 112.",
        choices: choices ?? (level === "self_harm" ? ["later"] : undefined),
      },
    },
    progress: { questions_used: 3, max_questions: 12 },
    expires_at: "2026-12-30T00:00:00Z",
  };
}

export function pausedError(view: SessionView): ApiError {
  return new ApiError(409, { error: { code: "SESSION_PAUSED", message: "session_paused", details: { view } } });
}
