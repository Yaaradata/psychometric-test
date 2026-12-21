import type { components } from "@/lib/api-types";

export type SessionView = components["schemas"]["SessionView"];
export type AnswerRequest = components["schemas"]["AnswerRequest"];

/** The only thing the chat needs from the backend. Real = HTTP; tests/dev = src/mocks/fakeGateway.ts. */
export interface SessionGateway {
  submitAnswer(req: AnswerRequest): Promise<SessionView>;
}

export class ApiError extends Error {
  constructor(public status: number, public code?: string, public details?: Record<string, unknown>) {
    super(code ?? String(status));
  }
}

/** Real gateway: POST /api/sessions/me/answers (cookie session). Swap in for the fake when the backend is merged. */
export function httpGateway(base = ""): SessionGateway {
  return {
    async submitAnswer(req) {
      const r = await fetch(`${base}/api/sessions/me/answers`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(req),
      });
      if (!r.ok) {
        const body = (await r.json().catch(() => ({}))) as { error?: { code?: string; details?: Record<string, unknown> } };
        throw new ApiError(r.status, body.error?.code, body.error?.details);
      }
      return (await r.json()) as SessionView;
    },
  };
}
