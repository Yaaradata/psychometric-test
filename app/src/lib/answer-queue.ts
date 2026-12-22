import type { components } from "./api-types";

/**
 * Offline answer queue (FR-02, AC-05, ADR-0012, threat C4).
 * Every answer is written to IndexedDB with a monotonic `client_seq` BEFORE it is sent.
 * Entries are sent in order, deleted the moment they are acknowledged, and replayed
 * after reconnect. Nothing is kept once acknowledged. New student clears everything.
 */

export type AnswerRequest = components["schemas"]["AnswerRequest"];
export type QuizAnswer = components["schemas"]["QuizAnswer"];
export type SessionView = components["schemas"]["SessionView"];

/** chat = AnswerRequest; quiz / tie-breaker / reality check = QuizAnswer. */
export type QueueEntry =
  | { client_seq: number; kind: "chat"; body: AnswerRequest }
  | { client_seq: number; kind: "quiz"; body: QuizAnswer };

export type SendResult =
  | { status: "ack"; view?: SessionView } // 2xx, including replayed=true
  | { status: "retry"; afterMs?: number } // no network, 5xx, 429 (Retry-After): keep the entry and stop
  | { status: "seq_gap"; expected: number } // 409 SEQ_GAP: renumber from details.expected_seq and resend
  | { status: "paused"; view?: SessionView } // 409 SESSION_PAUSED: keep entries, stop, show the distress view (C3)
  | { status: "conflict"; view?: SessionView } // 409 STATE_CONFLICT: stale tap ignored by the server; drop, show current view
  | { status: "blocked"; code: number } // 401 / 410: keep entries, stop, tell the UI (never drop answers silently)
  | { status: "reject"; code: number; error?: string }; // other 4xx: will never succeed, drop and report

/** Real: answer-transport.ts. Fake: src/mocks/fake-answer-api.ts. */
export type Transport = (entry: QueueEntry) => Promise<SendResult>;

export type SaveState = "saved" | "pending";

export interface QueueHooks {
  onAck?: (e: QueueEntry, view?: SessionView) => void;
  onReject?: (e: QueueEntry, code: number, error?: string) => void;
  onPaused?: (view?: SessionView) => void;
  onBlocked?: (code: number) => void;
}

const DB_NAME = "career-guide-queue";
const ENTRIES = "entries";
const META = "meta";

function req<T>(r: IDBRequest<T>): Promise<T> {
  return new Promise((res, rej) => {
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}

function done(tx: IDBTransaction): Promise<void> {
  return new Promise((res, rej) => {
    tx.oncomplete = () => res();
    tx.onerror = () => rej(tx.error);
    tx.onabort = () => rej(tx.error);
  });
}

export class AnswerQueue {
  private dbp: Promise<IDBDatabase>;
  private flushing: Promise<void> | null = null;
  private lock: Promise<void> = Promise.resolve();
  private gen = 0; // bumped by clear(): a late answer from the old session must not touch the new one
  private lastGap: number | null = null;
  /** Seq a direct call may have consumed (outcome unknown). Held until that call is acked/rejected. */
  private reserved: number | null = null;
  private again = false;
  private attempts = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private listeners = new Set<(s: SaveState) => void>();

  constructor(
    private transport: Transport,
    private hooks: QueueHooks = {},
    dbName = DB_NAME,
  ) {
    this.dbp = new Promise((res, rej) => {
      const o = indexedDB.open(dbName, 1);
      o.onupgradeneeded = () => {
        o.result.createObjectStore(ENTRIES, { keyPath: "client_seq" });
        o.result.createObjectStore(META);
      };
      o.onsuccess = () => res(o.result);
      o.onerror = () => rej(o.error);
    });
  }

  /** Writes the answer durably with the next client_seq, then tries to send. Returns the seq. */
  async enqueue(kind: "chat", body: Omit<AnswerRequest, "client_seq">): Promise<number>;
  async enqueue(kind: "quiz", body: Omit<QuizAnswer, "client_seq">): Promise<number>;
  async enqueue(kind: "chat" | "quiz", body: Omit<AnswerRequest, "client_seq"> | Omit<QuizAnswer, "client_seq">): Promise<number> {
    const db = await this.dbp;
    const tx = db.transaction([ENTRIES, META], "readwrite");
    const meta = tx.objectStore(META);
    const seq = ((await req(meta.get("last_seq"))) as number | undefined ?? 0) + 1;
    meta.put(seq, "last_seq");
    tx.objectStore(ENTRIES).put({ client_seq: seq, kind, body: { ...body, client_seq: seq } });
    await done(tx);
    await this.notify();
    void this.flush();
    return seq;
  }

  /**
   * The queue is the ONLY allocator of client_seq. Session calls that carry a client_seq
   * (/continue, /confirm, /distress/resume) go through here: it holds the flush lock, calls `fn`
   * with the first pending seq (or the next free one), and on success renumbers the pending entries
   * after it. It works even while the queue is paused, so a distress resume can jump ahead of
   * paused entries. A SEQ_GAP is retried once with the server's expected seq.
   */
  async sendDirect(fn: (seq: number) => Promise<SendResult>): Promise<SendResult> {
    const result = await this.withLock(async () => {
      const gen = this.gen;
      // Older answers go first: a direct call must not jump ahead of them or reuse a seq they hold.
      // While a seq is reserved the pending entries already sit after it: do not drain them.
      const held = this.reserved;
      if (held === null) {
        const stop = await this.run(true);
        if (gen !== this.gen) return { status: "retry" } as SendResult;
        if (stop && stop.status !== "paused") return stop; // retry / blocked / stuck: report it, do not call fn
      }
      const pending = await this.pending();
      const lastSeq = ((await this.getMeta("last_seq")) as number | undefined) ?? 0;
      // Empty queue: next free seq. Only a paused drain (distress resume) leaves entries to jump ahead of.
      let seq = held ?? (pending.length ? pending[0].client_seq : lastSeq + 1);
      let r: SendResult;
      try {
        r = await fn(seq);
        if (r.status === "seq_gap") {
          seq = r.expected;
          r = await fn(seq);
        }
        if (held === null && r.status === "ack" && r.view?.replayed === true && pending.length && gen === this.gen) {
          // Replay: the server already applied pending[0] under this seq (its ack was lost), so this
          // call did nothing. Drop that entry as applied and send the direct call under the next seq.
          const first = pending[0];
          await this.remove(first.client_seq);
          this.hooks.onAck?.(first);
          seq++;
          r = await fn(seq);
        }
      } catch {
        r = { status: "retry" };
      }
      if (gen !== this.gen) return r; // session switched while in flight: the new session's seqs are not ours to touch
      if (r.status === "ack" || r.status === "conflict") {
        this.reserved = null;
        await this.resequence(seq + 1);
      } else if (r.status === "retry") {
        // Unknown outcome: the server may have applied fn at `seq`. Keep that seq for the next direct
        // call and move the pending entries behind it, so the queue never reuses it (it would be
        // answered "replayed" and the answer deleted unsaved).
        this.reserved = seq;
        await this.resequence(seq + 1);
      } else {
        this.reserved = null; // paused / blocked / reject: definitively not applied under this seq
      }
      return r;
    });
    void this.flush();
    return result;
  }

  private async getMeta(key: string): Promise<unknown> {
    const db = await this.dbp;
    return req(db.transaction(META).objectStore(META).get(key));
  }

  /** Serialises flush runs and direct sends. */
  private withLock<T>(fn: () => Promise<T>): Promise<T> {
    const run = this.lock.then(fn, fn);
    this.lock = run.then(() => undefined, () => undefined);
    return run;
  }

  /** Session switch / resume: drop everything and continue numbering after the server's SessionView.last_seq. */
  async reset(lastSeq = 0): Promise<void> {
    await this.clear();
    if (lastSeq > 0) {
      const db = await this.dbp;
      const tx = db.transaction(META, "readwrite");
      tx.objectStore(META).put(lastSeq, "last_seq");
      await done(tx);
    }
  }

  /** Renumber the pending entries (in order) from `start`, closing any hole left by a dropped answer. */
  private async resequence(start: number): Promise<void> {
    const db = await this.dbp;
    const tx = db.transaction([ENTRIES, META], "readwrite");
    const store = tx.objectStore(ENTRIES);
    const all = (await req(store.getAll())) as QueueEntry[];
    store.clear();
    let seq = start;
    for (const e of all) {
      store.put({ ...e, client_seq: seq, body: { ...e.body, client_seq: seq } });
      seq++;
    }
    tx.objectStore(META).put(seq - 1, "last_seq");
    await done(tx);
  }

  async pending(): Promise<QueueEntry[]> {
    const db = await this.dbp;
    return req(db.transaction(ENTRIES).objectStore(ENTRIES).getAll()) as Promise<QueueEntry[]>;
  }

  async state(): Promise<SaveState> {
    return (await this.pending()).length ? "pending" : "saved";
  }

  subscribe(fn: (s: SaveState) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  /** Sends pending entries in client_seq order; stops at the first one that cannot be delivered. */
  flush(): Promise<void> {
    if (this.flushing) {
      this.again = true; // an enqueue landed while running: go round once more
      return this.flushing;
    }
    this.flushing = this.withLock(async () => {
      if (this.reserved !== null) return; // the direct call holding the reserved seq goes first
      do {
        this.again = false;
        await this.run();
      } while (this.again);
    }).finally(() => {
      this.flushing = null;
    });
    return this.flushing;
  }

  /** Sends pending entries until one cannot be delivered. Returns that stopping result, or null when the queue drained. */
  private async run(quietPause = false): Promise<SendResult | null> {
    let stop: SendResult | null = null;
    for (;;) {
      const [first] = await this.pending(); // keyPath order = ascending client_seq
      if (!first) break;
      const gen = this.gen;
      let r: SendResult;
      try {
        r = await this.transport(first);
      } catch {
        r = { status: "retry" };
      }
      if (gen !== this.gen) { stop = { status: "retry" }; break; } // session switched while this was in flight: drop the late answer
      if (r.status !== "seq_gap") this.lastGap = null;
      if (r.status === "retry") {
        this.scheduleRetry(r.afterMs);
        stop = r;
        break;
      }
      if (r.status === "paused") {
        if (!quietPause) this.hooks.onPaused?.(r.view);
        stop = r;
        break;
      }
      if (r.status === "blocked") {
        this.hooks.onBlocked?.(r.code);
        stop = r;
        break;
      }
      if (r.status === "seq_gap") {
        // A replay of an applied seq is answered 200 (idempotent), so a gap means a hole before
        // this entry: renumber the pending entries from expected_seq and resend. Stop only when
        // the server names the same expected_seq twice (renumbering did not help).
        if (this.lastGap === r.expected) {
          this.lastGap = null;
          stop = { status: "retry" };
          break;
        }
        this.lastGap = r.expected;
        if (gen !== this.gen) { stop = { status: "retry" }; break; }
        await this.resequence(r.expected);
        continue;
      }
      this.attempts = 0;
      if (gen !== this.gen) { stop = { status: "retry" }; break; } // clear()+enqueue may have landed during the awaits above
      await this.remove(first.client_seq);
      if (r.status === "ack" || r.status === "conflict") this.hooks.onAck?.(first, r.view); // conflict = stale tap ignored, current view returned
      else this.hooks.onReject?.(first, r.code, r.error);
      await this.notify();
    }
    await this.notify();
    return stop;
  }

  /** Backoff while online: 1s, 2s, 4s ... capped at 30s; a Retry-After from the server wins if longer. */
  private scheduleRetry(afterMs?: number): void {
    if (this.timer || (typeof navigator !== "undefined" && navigator.onLine === false)) return;
    const delay = Math.max(afterMs ?? 0, Math.min(30_000, 1000 * 2 ** this.attempts));
    this.attempts++;
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.flush();
    }, delay);
  }

  private async remove(seq: number): Promise<void> {
    const db = await this.dbp;
    const tx = db.transaction(ENTRIES, "readwrite");
    tx.objectStore(ENTRIES).delete(seq);
    await done(tx);
  }

  /** New student: drop every entry and reset the counter. */
  async clear(): Promise<void> {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.attempts = 0;
    this.lastGap = null;
    this.reserved = null;
    this.gen++;
    const db = await this.dbp;
    const tx = db.transaction([ENTRIES, META], "readwrite");
    tx.objectStore(ENTRIES).clear();
    tx.objectStore(META).clear();
    await done(tx);
    await this.notify();
  }

  private async notify(): Promise<void> {
    const s = await this.state();
    this.listeners.forEach((f) => f(s));
  }
}
