import { ApiError, type SessionApi, type SessionView } from "@/lib/session-api";

/** In-memory stand-in for the sessions API (YAA-75). Codes: GKKM22 works, EXPR22 expired, WTRS22 locked. */
const view: SessionView = {
  state: "QUIZ",
  mode: "ai",
  step: { kind: "welcome_back" } as unknown as SessionView["step"],
  progress: { questions_used: 12, max_questions: 12, quiz_done: 12, quiz_total: 30 },
  expires_at: new Date(Date.now() + 7 * 864e5).toISOString(),
};

export const fakeApi: SessionApi = {
  async createSession() {
    return { resume_code: "GKKM22", expires_at: view.expires_at, view };
  },
  async resumeSession(code) {
    if (code === "GKKM22") return view;
    if (code === "EXPR22") throw new ApiError(410, "SESSION_EXPIRED");
    if (code === "WTRS22") throw new ApiError(429, "RESUME_LOCKED");
    throw new ApiError(404, "INVALID_CODE");
  },
  async forgetMySession() {},
  async continueSession() {
    return view;
  },
};
