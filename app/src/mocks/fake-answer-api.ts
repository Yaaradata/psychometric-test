import type { QueueEntry, SendResult, Transport } from "@/lib/answer-queue";

/**
 * FAKE backend for the answer endpoints (mirrors api/openapi.yaml: idempotent on client_seq).
 * Used only by tests until the real endpoints are wired; swap `fake.transport` for `httpTransport`.
 */
export function createFakeAnswerApi() {
  const saved: QueueEntry[] = []; // stands in for the DB
  const seen = new Set<number>();
  const api = {
    online: true,
    saved,
    sendCount: 0,
    transport: (async (entry: QueueEntry): Promise<SendResult> => {
      if (!api.online) return { status: "retry" };
      api.sendCount++;
      if (!seen.has(entry.client_seq)) {
        seen.add(entry.client_seq);
        saved.push(entry);
      }
      return { status: "ack" };
    }) as Transport,
  };
  return api;
}
