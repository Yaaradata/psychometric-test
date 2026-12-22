import { describe, expect, it } from "vitest";
import { createHttpTransport } from "./answer-transport";
import type { QueueEntry } from "./answer-queue";

const entry = { client_seq: 3, kind: "chat", body: { client_seq: 3 } } as unknown as QueueEntry;
const t = (status: number, body: unknown = {}, headers: Record<string, string> = {}) =>
  createHttpTransport((async () => new Response(JSON.stringify(body), { status, headers })) as typeof fetch)(entry);
const err = (code: string, details: object = {}) => ({ error: { code, message: "x", details } });

describe("httpTransport", () => {
  it("200 -> ack with view (replayed included)", async () => {
    expect(await t(200, { state: "X", replayed: true })).toMatchObject({ status: "ack" });
  });
  it("409 SEQ_GAP -> seq_gap with expected", async () => {
    expect(await t(409, err("SEQ_GAP", { expected_seq: 2 }))).toEqual({ status: "seq_gap", expected: 2 });
  });
  it("409 SESSION_PAUSED -> paused with view", async () => {
    expect(await t(409, err("SESSION_PAUSED", { view: { a: 1 } }))).toEqual({ status: "paused", view: { a: 1 } });
  });
  it("409 STATE_CONFLICT -> conflict with view", async () => {
    expect(await t(409, err("STATE_CONFLICT", { view: { a: 2 } }))).toEqual({ status: "conflict", view: { a: 2 } });
  });
  it("422 -> reject with error code", async () => {
    expect(await t(422, err("TEXT_TOO_LONG"))).toEqual({ status: "reject", code: 422, error: "TEXT_TOO_LONG" });
  });
  it("401 and 410 -> blocked", async () => {
    expect(await t(401)).toEqual({ status: "blocked", code: 401 });
    expect(await t(410)).toEqual({ status: "blocked", code: 410 });
  });
  it("429 -> retry honouring Retry-After", async () => {
    expect(await t(429, {}, { "Retry-After": "7" })).toEqual({ status: "retry", afterMs: 7000 });
  });
  it("5xx -> retry", async () => {
    expect(await t(503)).toEqual({ status: "retry" });
  });
  it("network error -> retry", async () => {
    const r = await createHttpTransport((async () => { throw new TypeError("x"); }) as typeof fetch)(entry);
    expect(r).toEqual({ status: "retry" });
  });
});
