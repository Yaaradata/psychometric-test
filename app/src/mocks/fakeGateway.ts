/**
 * FAKE backend for the chat (YAA-76). Not product code: replace with httpGateway() when the
 * /api/sessions/me/answers endpoint is merged. Only shapes SessionView per api/openapi.yaml.
 * Script: C1 stage -> C2 12th group -> "Other" text -> (nearest-group Yes/No | kept) -> confirmation.
 */
import en from "@strings/en.json";
import type { AnswerRequest, SessionGateway, SessionView } from "@/lib/session-client";

const EXPIRES = "2030-01-01T00:00:00Z";
const GROUPS = ["Maths–Biology", "Maths–Computer Science", "Commerce", "Arts"];

function nearest(text: string): string[] {
  const t = text.toLowerCase();
  if (/maths/.test(t) && /physics/.test(t) && /chemistry/.test(t)) return [GROUPS[0], GROUPS[1]];
  return [];
}

export function fakeGateway(opts: { tapOnly?: boolean; lastSeq?: number } = {}): SessionGateway & { initial(): SessionView; calls: AnswerRequest[] } {
  const tapOnly = !!opts.tapOnly;
  let used = 1;
  let last = opts.lastSeq ?? 0;
  let words = "";
  const calls: AnswerRequest[] = [];
  const view = (v: Partial<SessionView> & Pick<SessionView, "step">): SessionView => ({
    state: "STAGE", mode: tapOnly ? "tap_only" : "ai", progress: { questions_used: used, max_questions: 12 }, expires_at: EXPIRES, last_seq: last, ...v,
  });
  const c1 = (): SessionView => view({ step: { kind: "question", slot: "education.stage", text: "Where are you now?", allow_text: !tapOnly, allow_skip: false,
    options: [{ value: "12", label: "In Class 12" }, { value: "college", label: "In college" }] } });
  const c2 = (): SessionView => view({ state: "CONVERSATION", step: { kind: "question", slot: "education.group", text: "Which group did you study in 12th?", allow_text: !tapOnly, allow_skip: false,
    options: GROUPS.map((g) => ({ value: g, label: g })).concat([{ value: "OTHER", label: "Other" }]) } });
  const confirm = (): SessionView => view({ state: "CONFIRMATION", step: { kind: "confirmation", summary: [] } });
  return {
    calls,
    initial: c1,
    async submitAnswer(req) {
      calls.push(req);
      last = req.client_seq;
      if (req.slot === "education.stage") { used = 2; return c2(); }
      if (req.slot === "education.group" && req.value === "OTHER") {
        return view({ state: "CONVERSATION", step: { kind: "question", slot: "education.group.other", text: "What did you study in 12th? Type your group or main subjects.", allow_text: !tapOnly, // ADR-0005 §5: tap-only = no text box
           allow_skip: true, options: [] } });
      }
      if (req.slot === "education.group.other") {
        if (req.input === "skip") return confirm();
        words = req.text ?? "";
        const near = nearest(words);
        if (near.length) {
          return view({ messages: [{ kind: "reply", text: `I could not match that exactly. The nearest groups are ${near[0]} and ${near[1]}. Is one of these yours?` }],
            step: { kind: "question", slot: "education.group.nearest", text: "Is one of these yours?", allow_text: false, allow_skip: false,
              options: [{ value: "yes", label: "Yes" }, { value: "no", label: "No" }] } });
        }
        return view({ state: "CONFIRMATION", messages: [{ kind: "reply", text: en.chat.otherKept }], step: confirm().step });
      }
      if (req.slot === "education.group.nearest") {
        return view({ state: "CONFIRMATION", messages: req.value === "no" ? [{ kind: "reply", text: en.chat.keptShort }] : [], step: confirm().step });
      }
      return confirm();
    },
  };
}
