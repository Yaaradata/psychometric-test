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
  onConflict?: (e: QueueEntry, view?: SessionView) => void;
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
   * The queue is the ONLY allocator of client_seq. Other session calls that carry a client_seq
   * (/continue, /confirm, /distress/resume) must take theirs here; they are sent directly, not queued.
   */
  async nextSeq(): Promise<number> {
    const db = await this.dbp;
    const tx = db.transaction(META, "readwrite");
    const seq = ((await req(tx.objectStore(META).get("last_seq"))) as number | undefined ?? 0) + 1;
    tx.objectStore(META).put(seq, "last_seq");
    await done(tx);
    return seq;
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
    this.flushing = (async () => {
      do {
        this.again = false;
        await this.run();
      } while (this.again);
    })().finally(() => {
      this.flushing = null;
    });
    return this.flushing;
  }

  private async run(): Promise<void> {
    for (;;) {
      const [first] = await this.pending(); // keyPath order = ascending client_seq
      if (!first) break;
      let r: SendResult;
      try {
        r = await this.transport(first);
      } catch {
        r = { status: "retry" };
      }
      if (r.status === "retry") {
        this.scheduleRetry(r.afterMs);
        break;
      }
      if (r.status === "paused") {
        this.hooks.onPaused?.(r.view);
        break;
      }
      if (r.status === "blocked") {
        this.hooks.onBlocked?.(r.code);
        break;
      }
      if (r.status === "seq_gap") {
        // A replay of an applied seq is answered 200 (idempotent), so a gap means a hole before
        // this entry: renumber the pending entries from expected_seq and resend. Once per stall.
        if (this.gapRetried) break;
        this.gapRetried = true;
        await this.resequence(r.expected);
        continue;
      }
      this.gapRetried = false;
      this.attempts = 0;
      await this.remove(first.client_seq);
      if (r.status === "ack") this.hooks.onAck?.(first, r.view);
      else if (r.status === "conflict") this.hooks.onConflict?.(first, r.view);
      else this.hooks.onReject?.(first, r.code, r.error);
      await this.notify();
    }
    await this.notify();
  }

  private gapRetried = false;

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
    this.gapRetried = false;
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
