import type { components } from "./api-types";

export type SessionView = components["schemas"]["SessionView"];
export type SessionCreated = components["schemas"]["SessionCreated"];
export type ApiErrorCode = components["schemas"]["Error"]["error"]["code"];

/** Thrown for any non-2xx answer; `code` is the contract's error code, or "NETWORK". */
export class ApiError extends Error {
  constructor(public status: number, public code: ApiErrorCode | "NETWORK") {
    super(code);
  }
}

/** The three calls this task needs. The mock in src/mocks implements the same shape. */
export interface SessionApi {
  createSession(): Promise<SessionCreated>;
  resumeSession(code: string): Promise<SessionView>;
  forgetMySession(): Promise<void>;
}

async function call(path: string, init: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, credentials: "same-origin", headers: { "content-type": "application/json" } });
  } catch {
    throw new ApiError(0, "NETWORK");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as components["schemas"]["Error"] | null;
    throw new ApiError(res.status, body?.error.code ?? "INTERNAL");
  }
  return res;
}

export const realApi: SessionApi = {
  async createSession() {
    return (await call("/sessions", { method: "POST" })).json();
  },
  async resumeSession(code) {
    return (await call("/sessions/resume", { method: "POST", body: JSON.stringify({ code }) })).json();
  },
  async forgetMySession() {
    await call("/sessions/me", { method: "DELETE" });
  },
};

/** One switch: NEXT_PUBLIC_API_MOCK=1 uses the fake. Drop the mock import to wire the real API. */
export async function getApi(): Promise<SessionApi> {
  if (process.env.NEXT_PUBLIC_API_MOCK === "1") return (await import("@/mocks/session-fake")).fakeApi;
  return realApi;
}
