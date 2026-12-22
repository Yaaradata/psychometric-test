import type { components } from "@/lib/api-types";
import { ApiError, type ErrorBody } from "@/lib/paused";

export type Report = components["schemas"]["Report"];
export type SessionView = components["schemas"]["SessionView"];
export type RatingKind = "clarity_before" | "clarity_after" | "sounds_like_you";

/** The four report calls. The screens only know this shape, so the mock in src/mocks/report.ts can be swapped for the real client. */
export interface ReportApi {
  build(): Promise<Report>;
  get(): Promise<Report>;
  rate(kind: RatingKind, value: number): Promise<void>;
  /** Returns the first extra tap step (a SessionView). The caller must route to it. */
  nudge(): Promise<SessionView>;
}

async function call(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(path, { credentials: "same-origin", headers: { "content-type": "application/json" }, ...init });
  if (!res.ok) {
    // 409 SESSION_PAUSED carries the S10 view; keep it so the screen can show S10.
    if (res.status === 409) {
      const body = (await res.json().catch(() => null)) as ErrorBody | null;
      if (body?.error?.code === "SESSION_PAUSED") throw new ApiError(409, body);
    }
    throw new Error(`HTTP ${res.status}`);
  }
  return res;
}

/** Real endpoints (api/openapi.yaml). */
export const httpReportApi: ReportApi = {
  build: async () => (await call("/api/sessions/me/report", { method: "POST" })).json(),
  get: async () => (await call("/api/sessions/me/report")).json(),
  rate: async (kind, value) => void (await call("/api/sessions/me/ratings", { method: "POST", body: JSON.stringify({ kind, value }) })),
  nudge: async () => (await call("/api/sessions/me/nudge", { method: "POST" })).json(),
};
