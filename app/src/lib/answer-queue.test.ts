import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { AnswerQueue } from "./answer-queue";
import { createFakeAnswerApi } from "@/mocks/fake-answer-api";

let n = 0;
const mk = (api = createFakeAnswerApi(), name = `q${++n}`) => ({ api, name, q: new AnswerQueue(api.transport, {}, name) });
const quiz = (i: number) => ({ item_id: `I${i}`, value: "love" as const });

describe("AnswerQueue", () => {
  let api: ReturnType<typeof createFakeAnswerApi>;
  beforeEach(() => { api = createFakeAnswerApi(); });

  it("AC-05: 10 answers given offline are saved once, in order, after reconnect", async () => {
    const { q } = mk(api);
    api.online = false;
    for (let i = 1; i <= 10; i++) await q.enqueue("quiz", quiz(i));
    expect(await q.state()).toBe("pending");
    expect(api.saved).toHaveLength(0);
    api.online = true;
    await q.flush();
    expect(api.saved.map((e) => e.client_seq)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    expect(await q.pending()).toEqual([]);
    expect(await q.state()).toBe("saved");
  });

  it("client_seq is monotonic and a replayed seq is saved once", async () => {
    const { q } = mk(api);
    api.online = false;
    const a = await q.enqueue("chat", { slot: "C1", input: "tap", value: "x" });
    const b = await q.enqueue("quiz", quiz(1));
    expect(b).toBe(a + 1);
    api.online = true;
    const [first] = await q.pending();
    await q.flush();
    await api.transport(first); // same client_seq sent again
    expect(api.saved.filter((e) => e.client_seq === first.client_seq)).toHaveLength(1);
  });

  it("stops at the first undeliverable entry and keeps order", async () => {
    const { q } = mk(api);
    api.online = false;
    await q.enqueue("quiz", quiz(1));
    await q.enqueue("quiz", quiz(2));
    await q.flush();
    expect(api.sendCount).toBe(0);
    expect((await q.pending()).map((e) => e.client_seq)).toEqual([1, 2]);
  });

  it("a reload while offline keeps pending answers", async () => {
    const { q, name } = mk(api);
    api.online = false;
    await q.enqueue("chat", { slot: "C3", input: "text", text: "robotics" });
    const reloaded = new AnswerQueue(api.transport, {}, name);
    expect(await reloaded.pending()).toHaveLength(1);
    const next = await reloaded.enqueue("quiz", quiz(1));
    expect(next).toBe(2); // counter survives the reload
  });

  it("keeps no answer text after acknowledgement", async () => {
    const { q, name } = mk(api);
    await q.enqueue("chat", { slot: "C3", input: "text", text: "secret words" });
    await q.flush();
    expect(await q.pending()).toEqual([]);
    const db = await new Promise<IDBDatabase>((r) => { const o = indexedDB.open(name); o.onsuccess = () => r(o.result); });
    const all = await new Promise<unknown[]>((r) => { const x = db.transaction("entries").objectStore("entries").getAll(); x.onsuccess = () => r(x.result); });
    expect(JSON.stringify(all)).not.toContain("secret words");
  });

  it("rejected (non-retryable) entries are dropped and reported, not blocking the queue", async () => {
    const rejected: number[] = [];
    const q = new AnswerQueue(async (e) => (e.client_seq === 1 ? { status: "reject", code: 422 } : { status: "ack" }), { onReject: (e) => rejected.push(e.client_seq) }, `q${++n}`);
    await q.enqueue("quiz", quiz(1));
    await q.enqueue("quiz", quiz(2));
    await q.flush();
    expect(rejected).toEqual([1]);
    expect(await q.pending()).toEqual([]);
  });

  it("New student clears the queue and resets the counter", async () => {
    const { q } = mk(api);
    api.online = false;
    await q.enqueue("quiz", quiz(1));
    await q.enqueue("quiz", quiz(2));
    await q.clear();
    expect(await q.pending()).toEqual([]);
    expect(await q.state()).toBe("saved");
    expect(await q.enqueue("quiz", quiz(1))).toBe(1);
  });
});
