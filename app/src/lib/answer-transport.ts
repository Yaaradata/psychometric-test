import type { QueueEntry, SendResult, SessionView, Transport } from "./answer-queue";

type ErrBody = { error?: { code?: string; details?: { view?: SessionView; expected_seq?: number } } };

/** Real transport. Chat answers go to /answers; quiz, tie-breaker and reality-check answers to /quiz. */
export function createHttpTransport(fetchImpl: typeof fetch = (...a) => fetch(...a)): Transport {
  return async (entry: QueueEntry): Promise<SendResult> => {
    const chat = entry.kind === "chat";
    let res: Response;
    try {
      res = await fetchImpl(chat ? "/api/sessions/me/answers" : "/api/sessions/me/quiz", {
        method: "POST",
        headers: { "content-type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(chat ? entry.body : { answers: [entry.body] }),
      });
    } catch {
      return { status: "retry" };
    }
    if (res.ok) return { status: "ack", view: (await res.json().catch(() => undefined)) as SessionView | undefined };
    if (res.status === 429) {
      const s = Number(res.headers.get("Retry-After"));
      return { status: "retry", afterMs: Number.isFinite(s) && s > 0 ? s * 1000 : undefined };
    }
    if (res.status >= 500) return { status: "retry" };
    if (res.status === 401 || res.status === 410) return { status: "blocked", code: res.status };
    const err = ((await res.json().catch(() => ({}))) as ErrBody).error;
    if (res.status === 409) {
      if (err?.code === "SEQ_GAP" && typeof err.details?.expected_seq === "number") return { status: "seq_gap", expected: err.details.expected_seq };
      if (err?.code === "SESSION_PAUSED") return { status: "paused", view: err.details?.view };
      if (err?.code === "STATE_CONFLICT") return { status: "conflict", view: err.details?.view };
    }
    return { status: "reject", code: res.status, error: err?.code };
  };
}

export const httpTransport: Transport = createHttpTransport();
