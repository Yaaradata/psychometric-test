// MOCK of POST /api/sessions/me/confirm for YAA-79. Replace with the real fetch when the endpoint is merged.
import type { components } from "@/lib/api-types";
import type { ConfirmApi } from "@/components/CheckAnswers";

type Step = components["schemas"]["Step"];
const o = (...l: string[]) => l.map((x) => ({ value: x.toLowerCase().replace(/\W+/g, "_"), label: x }));
const SUBJ = o("Maths", "Physics", "Chemistry", "Biology", "Computer Science", "Commerce");

export const mockStep = (): Step => ({
  kind: "confirmation",
  idea_choices: [{ value: "CAR-YT", label: "Video creator" }, { value: "CAR-MKT", label: "Digital marketer" }],
  summary: [
    { slot: "education.group", label: "Your 12th group", value_label: "Maths, Physics, Chemistry", chips: ["Maths, Physics, Chemistry"], editable: true, group: "about_you", options: o("Maths, Physics, Chemistry", "Commerce", "Other") },
    { slot: "subjects.liked", label: "Subjects you like", value_label: "Maths", chips: ["Maths"], values: ["maths"], editable: true, group: "about_you", multi: true, max_select: 3, options: SUBJ },
    { slot: "subjects.hardest", label: "Hardest subject", value_label: "Biology", chips: ["Biology", "Astronomy"], values: ["biology", "other"], editable: true, group: "about_you", multi: true, max_select: 3, options: [...SUBJ.filter((x) => x.value !== "maths"), ...o("Other")] },
    { slot: "idea.career", label: "Your career idea", value_label: "YouTuber", chips: ["YouTuber"], editable: true, group: "your_idea", options: [] },
    { slot: "plans.earn", label: "Earning soon", value_label: "Yes", chips: ["Yes"], editable: true, group: "your_plans", options: o("Yes", "No", "Not sure") },
  ],
});

/** Keeps the question count fixed: edits never ask anything new (AC-25). */
export function mockApi(onDone: () => void, state: { step: Step } = { step: mockStep() }): ConfirmApi & { calls: string[]; edits: { slot: string; value: string | string[] }[] } {
  const calls: string[] = [];
  const edits: { slot: string; value: string | string[] }[] = [];
  type R = NonNullable<Step["summary"]>[number];
  // "other" stays selected: the typed words (chips that match no option) are kept, as the API does.
  const label = (r: R, v: string | string[]) => {
    const vs = Array.isArray(v) ? v : [v];
    const known = new Set(r.options?.map((p) => p.label));
    const typed = vs.includes("other") ? (r.chips ?? []).filter((c) => !known.has(c)) : [];
    return [...vs.filter((x) => x !== "other").map((x) => r.options?.find((p) => p.value === x)?.label ?? x), ...typed];
  };
  return {
    calls,
    edits,
    async edit(slot, value) {
      calls.push(`edit:${slot}`);
      edits.push({ slot, value });
      state.step = { ...state.step, summary: state.step.summary!.map((r) => (r.slot === slot ? { ...r, values: Array.isArray(value) ? value : [value], chips: label(r, value), value_label: label(r, value).join(", ") } : r)) };
      return state.step;
    },
    async pickIdea(id) {
      calls.push(`idea:${id}`);
      const c = state.step.idea_choices?.find((x) => x.value === id);
      state.step = { ...state.step, idea_choices: [], summary: state.step.summary!.map((r) => (r.slot === "idea.career" ? { ...r, chips: [c?.label ?? "Not sure"] } : r)) };
      return state.step;
    },
    async done() { calls.push("done"); onDone(); return { kind: "quiz_item" } as Step; },
  };
}
