import { ApiError, type ErrorBody, type SessionView } from "./paused";

export type DistressChoice = "continue" | "start_fresh" | "later";

async function send(path: string, init?: RequestInit): Promise<SessionView> {
  const res = await fetch(path, { credentials: "include", headers: { "content-type": "application/json" }, ...init });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, (body ?? { error: { code: "UNKNOWN", message: res.statusText } }) as ErrorBody);
  return body as SessionView;
}

/** POST /api/sessions/me/distress/resume - the only student write accepted while paused. */
export function resumeAfterDistress(choice: DistressChoice, clientSeq: number): Promise<SessionView> {
  return send("/api/sessions/me/distress/resume", { method: "POST", body: JSON.stringify({ choice, client_seq: clientSeq }) });
}

/** GET /api/sessions/me - after a self-harm pause this arms `continue` (C3). */
export function getSession(): Promise<SessionView> {
  return send("/api/sessions/me", { method: "GET" });
}
