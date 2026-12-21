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
  | { status: "retry" } // no network, 5xx, 429: keep the entry and stop
  | { status: "reject"; code: number }; // other 4xx: will never succeed, drop and report

/** Real: answer-transport.ts. Fake: src/mocks/fake-answer-api.ts. */
export type Transport = (entry: QueueEntry) => Promise<SendResult>;

export type SaveState = "saved" | "pending";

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
  private listeners = new Set<(s: SaveState) => void>();

  constructor(
    private transport: Transport,
    private hooks: { onAck?: (e: QueueEntry, view?: SessionView) => void; onReject?: (e: QueueEntry, code: number) => void } = {},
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
      if (r.status === "retry") break;
      await this.remove(first.client_seq);
      if (r.status === "ack") this.hooks.onAck?.(first, r.view);
      else this.hooks.onReject?.(first, r.code);
      await this.notify();
    }
    await this.notify();
  }

  private async remove(seq: number): Promise<void> {
    const db = await this.dbp;
    const tx = db.transaction(ENTRIES, "readwrite");
    tx.objectStore(ENTRIES).delete(seq);
    await done(tx);
  }

  /** New student: drop every entry and reset the counter. */
  async clear(): Promise<void> {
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
