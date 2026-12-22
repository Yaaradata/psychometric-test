import { afterEach, describe, expect, it, vi } from "vitest";
import { createConfirmApi } from "./confirm-api";

afterEach(() => vi.unstubAllGlobals());

describe("createConfirmApi", () => {
  it("posts edits and done to /api/sessions/me/confirm with a rising client_seq", async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      expect(url).toBe("/api/sessions/me/confirm");
      bodies.push(JSON.parse(init.body as string));
      return new Response(JSON.stringify({ state: "CONFIRMATION", step: { kind: "confirmation" } }), { status: 200 });
    }));
    const api = createConfirmApi(4);
    await api.edit("plans.earn", "yes");
    await api.pickIdea("none");
    await api.done();
    expect(bodies).toEqual([
      { client_seq: 5, edits: [{ slot: "plans.earn", value: "yes" }] },
      { client_seq: 6, idea_career_id: "none" },
      { client_seq: 7, done: true },
    ]);
  });
  it("throws on a non-2xx answer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: { code: "STATE_CONFLICT", message: "x" } }), { status: 409 })));
    await expect(createConfirmApi(0).done()).rejects.toMatchObject({ status: 409 });
  });
});
