import type { components } from "./api-types";
import type { ConfirmApi } from "@/components/CheckAnswers";
import { ApiError, type ErrorBody } from "./paused";

type SessionView = components["schemas"]["SessionView"];
type Step = components["schemas"]["Step"];

async function post(body: unknown): Promise<SessionView> {
  const res = await fetch("/api/sessions/me/confirm", {
    method: "POST",
    credentials: "same-origin",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const json = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, (json ?? { error: { code: "INTERNAL", message: res.statusText } }) as ErrorBody);
  return json as SessionView;
}

/** Real client for POST /api/sessions/me/confirm. client_seq continues after the server's last applied seq (ADR-0012). */
export function createConfirmApi(lastSeq: number, onView?: (v: SessionView) => void): ConfirmApi {
  let seq = lastSeq;
  const send = async (body: Record<string, unknown>): Promise<Step> => {
    seq += 1;
    try {
      const view = await post({ client_seq: seq, ...body });
      seq = Math.max(seq, view.last_seq ?? seq);
      onView?.(view);
      return view.step;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.body.error.code === "SESSION_PAUSED") {
        const v = e.body.error.details?.view as SessionView | undefined;
        if (v) onView?.(v);
      }
      if (e instanceof ApiError && e.status === 409 && e.body.error.code === "SEQ_GAP") {
        const expected = e.body.error.details?.expected_seq;
        if (typeof expected === "number") seq = expected - 1;
      }
      throw e;
    }
  };
  return {
    edit: (slot, value) => send({ edits: [{ slot, value }] }),
    pickIdea: (id) => send({ idea_career_id: id }),
    done: () => send({ done: true }),
  };
}
