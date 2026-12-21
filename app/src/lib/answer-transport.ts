import type { QueueEntry, SendResult, SessionView, Transport } from "./answer-queue";

/** Real transport. Chat answers go to /answers; quiz, tie-breaker and reality-check answers to /quiz. */
export const httpTransport: Transport = async (entry: QueueEntry): Promise<SendResult> => {
  const chat = entry.kind === "chat";
  let res: Response;
  try {
    res = await fetch(chat ? "/api/sessions/me/answers" : "/api/sessions/me/quiz", {
      method: "POST",
      headers: { "content-type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(chat ? entry.body : { answers: [entry.body] }),
    });
  } catch {
    return { status: "retry" };
  }
  if (res.ok) return { status: "ack", view: (await res.json().catch(() => undefined)) as SessionView | undefined };
  if (res.status >= 500 || res.status === 429) return { status: "retry" };
  return { status: "reject", code: res.status };
};
