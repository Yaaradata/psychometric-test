import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { AnswerQueue } from "./answer-queue";
import { createFakeAnswerApi } from "@/mocks/fake-answer-api";

let n = 0;
import type { QueueEntry, SendResult, Transport } from "./answer-queue";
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

  // strict server: applies only client_seq === expected; stands in for the API's SEQ_GAP rule
  const strictServer = (start = 1, hook?: (e: QueueEntry) => SendResult | undefined) => {
    const st = { expected: start, applied: [] as number[] };
    const transport: Transport = async (e) => {
      const forced = hook?.(e);
      if (forced) return forced;
      if (e.client_seq < st.expected) return { status: "ack" };
      if (e.client_seq > st.expected) return { status: "seq_gap", expected: st.expected };
      st.applied.push(e.client_seq);
      st.expected++;
      return { status: "ack" };
    };
    return { st, transport };
  };

  it("SEQ_GAP: renumbers from expected_seq so a whole offline batch is not lost", async () => {
    const { st, transport } = strictServer(1);
    const q = new AnswerQueue(transport, {}, `q${++n}`);
    await q.reset(2); // two seqs spent on calls the server never applied: a hole
    for (let i = 0; i < 4; i++) await q.enqueue("quiz", quiz(1)); // seq 3..6, server expects 1
    await q.flush();
    await q.flush();
    expect(st.applied).toEqual([1, 2, 3, 4]);
    expect(await q.pending()).toEqual([]);
  });

  it("a dropped 422 leaves no hole: later answers are still saved in order", async () => {
    const { st, transport } = strictServer(1, (e) => ((e.body as { item_id?: string }).item_id === "I2" ? { status: "reject", code: 422 } : undefined));
    const q = new AnswerQueue(transport, {}, `q${++n}`);
    for (let i = 1; i <= 4; i++) await q.enqueue("quiz", quiz(i));
    await q.flush();
    await q.flush();
    expect(st.applied).toEqual([1, 2, 3]);
    expect(await q.pending()).toEqual([]);
  });

  it("SESSION_PAUSED keeps the entries, stops, and passes the view up", async () => {
    const views: unknown[] = [];
    const q = new AnswerQueue(async () => ({ status: "paused", view: { x: 1 } as never }), { onPaused: (v) => views.push(v) }, `q${++n}`);
    await q.enqueue("quiz", quiz(1));
    await q.flush();
    expect(views[0]).toEqual({ x: 1 });
    expect((await q.pending()).length).toBe(1);
  });

  it("STATE_CONFLICT counts as an ack: drops the stale entry and passes the current view up", async () => {
    const views: unknown[] = [];
    const q = new AnswerQueue(async () => ({ status: "conflict", view: { y: 1 } as never }), { onAck: (_e, v) => views.push(v) }, `q${++n}`);
    await q.enqueue("quiz", quiz(1));
    await q.flush();
    expect(views).toEqual([{ y: 1 }]);
    expect(await q.pending()).toEqual([]);
  });

  it("401/410 keep the entries and tell the UI", async () => {
    const codes: number[] = [];
    const q = new AnswerQueue(async () => ({ status: "blocked", code: 401 }), { onBlocked: (c) => codes.push(c) }, `q${++n}`);
    await q.enqueue("quiz", quiz(1));
    await q.flush();
    expect(codes[0]).toBe(401);
    expect((await q.pending()).length).toBe(1);
  });

  it("the queue is the only seq allocator: sendDirect() and reset(lastSeq)", async () => {
    const { q } = mk(api);
    api.online = false;
    const used: number[] = [];
    await q.sendDirect(async (s) => (used.push(s), { status: "ack" }));
    expect(used).toEqual([1]);
    expect(await q.enqueue("quiz", quiz(1))).toBe(2);
    await q.reset(7); // resumed an older session whose last_seq is 7
    expect(await q.pending()).toEqual([]);
    expect(await q.enqueue("quiz", quiz(1))).toBe(8);
  });

  it("pause -> resume: the direct call takes the first pending seq and the paused entry follows it", async () => {
    let paused = true;
    const { st, transport } = strictServer(1, (e) => (paused && !(e.body as { direct?: boolean }).direct ? { status: "paused" } : undefined));
    const q = new AnswerQueue(transport, {}, `q${++n}`);
    await q.enqueue("quiz", quiz(1)); // seq 1, answered ok? paused -> kept
    await q.flush();
    expect((await q.pending()).map((e) => e.client_seq)).toEqual([1]);
    // distress resume is sent outside the pause check but carries the first pending seq
    const r = await q.sendDirect(async (seq) => transport({ client_seq: seq, kind: "chat", body: { client_seq: seq, direct: true } as never }));
    expect(r.status).toBe("ack");
    expect(st.applied).toEqual([1]);
    expect((await q.pending()).map((e) => e.client_seq)).toEqual([2]);
    paused = false;
    await q.flush();
    expect(st.applied).toEqual([1, 2]);
    expect(await q.pending()).toEqual([]);
  });

  it("gapRetried does not stick: a gap, then a pause, then another gap is still renumbered", async () => {
    const script: SendResult[] = [{ status: "seq_gap", expected: 1 }, { status: "paused" }, { status: "seq_gap", expected: 1 }];
    const sent: number[] = [];
    const q = new AnswerQueue(async (e) => {
      const next = script.shift();
      if (next) return next;
      sent.push(e.client_seq);
      return { status: "ack" };
    }, {}, `q${++n}`);
    await q.reset(1);
    await q.enqueue("quiz", quiz(1));
    await q.flush();
    await q.flush();
    expect(sent).toEqual([1]);
    expect(await q.pending()).toEqual([]);
  });

  it("the same expected_seq twice in a row stops the queue instead of looping", async () => {
    let calls = 0;
    const q = new AnswerQueue(async () => (calls++, { status: "seq_gap", expected: 1 }), {}, `q${++n}`);
    await q.enqueue("quiz", quiz(1));
    await q.flush();
    expect(calls).toBeLessThanOrEqual(4); // terminates (enqueue + flush may each run one pass)
    expect((await q.pending()).length).toBe(1);
  });

  it("clear() while a send is in flight: the late ack cannot delete the new session's seq 1", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    let first = true;
    const q = new AnswerQueue(async () => {
      if (first) { first = false; await gate; return { status: "ack" }; }
      return { status: "retry" };
    }, {}, `q${++n}`);
    await q.enqueue("quiz", quiz(1)); // seq 1, in flight
    await new Promise((r) => setTimeout(r, 10));
    const clearing = q.clear();
    await clearing;
    const q2seq = await q.enqueue("quiz", quiz(2)); // new session seq 1
    expect(q2seq).toBe(1);
    release();
    await new Promise((r) => setTimeout(r, 20));
    expect((await q.pending()).map((e) => e.client_seq)).toEqual([1]);
  });

  // Strict server that, like service.continue_, answers a replayed seq as ack + replayed=true and applies nothing.
  const replayServer = (lostAckOnce = false) => {
    const st = { expected: 1, applied: [] as string[] };
    let lose = lostAckOnce;
    const label = (e: QueueEntry) => (e.kind === "quiz" ? `answer ${(e.body as { item_id: string }).item_id}` : "continue");
    const handle = (e: QueueEntry): SendResult => {
      if (e.client_seq < st.expected) return { status: "ack", view: { replayed: true } as never };
      if (e.client_seq > st.expected) return { status: "seq_gap", expected: st.expected };
      st.applied.push(`${e.client_seq}:${label(e)}`);
      st.expected++;
      return { status: "ack" };
    };
    const transport: Transport = async (e) => {
      const r = handle(e);
      if (lose && r.status === "ack" && !(r.view as { replayed?: boolean } | undefined)?.replayed) { lose = false; return { status: "retry" }; }
      return r;
    };
    return { st, transport };
  };

  it("lost ack then Continue: the answer is not duplicated and the continue is applied", async () => {
    const { st, transport } = replayServer(true);
    const q = new AnswerQueue(transport, {}, `q${++n}`);
    await q.enqueue("quiz", quiz(1)); // applied by the server, ack lost -> still pending (seq 1)
    expect((await q.pending()).map((e) => e.client_seq)).toEqual([1]);
    const r = await q.sendDirect((seq) => transport({ client_seq: seq, kind: "chat", body: { client_seq: seq } as never }));
    expect(r.status).toBe("ack");
    expect(st.applied).toEqual(["1:answer I1", "2:continue"]);
    expect(await q.pending()).toEqual([]);
  });

  it("sendDirect with an answer pending under retry: the answer goes first, or fn is not called", async () => {
    let fail = true;
    const { st, transport } = replayServer();
    const t: Transport = async (e) => (fail && e.kind === "quiz" ? { status: "retry" } : transport(e));
    const q = new AnswerQueue(t, {}, `q${++n}`);
    await q.enqueue("quiz", quiz(1));
    let called = 0;
    const r = await q.sendDirect(async (seq) => (called++, transport({ client_seq: seq, kind: "chat", body: { client_seq: seq } as never })));
    expect(r.status).toBe("retry");
    expect(called).toBe(0);
    expect(st.applied).toEqual([]);
    fail = false;
    const r2 = await q.sendDirect(async (seq) => transport({ client_seq: seq, kind: "chat", body: { client_seq: seq } as never }));
    expect(r2.status).toBe("ack");
    expect(st.applied).toEqual(["1:answer I1", "2:continue"]);
  });

  it("C3: a direct call whose response is lost reserves its seq; the queue never reuses it", async () => {
    let dropResponse = true;
    const { st, transport } = strictServer(1);
    // the answer stays pending: the session is paused
    let paused = true;
    const t: Transport = async (e) => (paused && e.kind === "quiz" ? { status: "paused" } : transport(e));
    const q2 = new AnswerQueue(t, {}, `q${++n}`);
    await q2.enqueue("quiz", quiz(1));
    expect((await q2.pending()).map((e) => e.client_seq)).toEqual([1]);
    const direct = (seq: number) => transport({ client_seq: seq, kind: "chat", body: { client_seq: seq, direct: true } as never });
    // server applies the call but the response is dropped
    const r1 = await q2.sendDirect(async (seq) => {
      const r = await direct(seq);
      return dropResponse ? { status: "retry" } : r;
    });
    expect(r1.status).toBe("retry");
    expect(st.applied).toContain(1);
    paused = false;
    await q2.flush(); // must not send the answer as seq 1
    expect(st.applied.filter((s) => s === 1)).toHaveLength(1);
    expect((await q2.pending()).map((e) => e.client_seq)).toEqual([2]);
    dropResponse = false;
    const r2 = await q2.sendDirect(direct); // retried under the same seq: replayed ack
    expect(r2.status).toBe("ack");
    await q2.flush();
    expect(st.applied).toEqual([1, 2]); // direct at 1, the answer saved at 2
    expect(await q2.pending()).toEqual([]);
  });
});
