import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionGate } from "./SessionGate";
import type { SessionView } from "@/lib/paused";
import en from "@strings/en.json";

const base = { mode: "tap_only", release: "R1", progress: { questions_used: 3, max_questions: 12 }, expires_at: "2030-01-01T00:00:00Z" };
const welcome = { ...base, state: "CONVERSATION", step: { kind: "welcome_back", text: "Welcome back. Continue?" }, last_seq: 4 } as SessionView;
const question = { ...base, state: "CONVERSATION", step: { kind: "question", slot: "worries", text: "Q?" }, last_seq: 5 } as SessionView;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function serve(after: SessionView) {
  const calls: { url: string; body?: string }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (u, init) => {
    calls.push({ url: String(u), body: init?.body as string | undefined });
    return String(u).endsWith("/continue") ? json(after) : json(welcome);
  });
  return calls;
}

afterEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

describe("SessionGate and welcome back (S11, FR-06)", () => {
  it("after an in-app move it continues by itself and shows the page with the real step", async () => {
    window.history.replaceState(null, "", "/chat");
    const calls = serve(question);
    render(<SessionGate inApp={() => true} navigate={vi.fn()}>{(v) => <p>step {v.step.slot}</p>}</SessionGate>);
    expect(await screen.findByText("step worries")).toBeInTheDocument();
    const cont = calls.find((c) => c.url.endsWith("/continue"));
    expect(JSON.parse(cont!.body!)).toEqual({ client_seq: 5 });
  });

  it("on a real return it asks first and continues only after the tap", async () => {
    window.history.replaceState(null, "", "/chat");
    const calls = serve(question);
    render(<SessionGate inApp={() => false} navigate={vi.fn()}>{(v) => <p>step {v.step.slot}</p>}</SessionGate>);
    const btn = await screen.findByRole("button", { name: en.welcomeBack.continue });
    expect(calls.some((c) => c.url.endsWith("/continue"))).toBe(false);
    await userEvent.setup().click(btn);
    expect(await screen.findByText("step worries")).toBeInTheDocument();
  });

  it("goes to the page for the session's state when it belongs elsewhere", async () => {
    window.history.replaceState(null, "", "/chat");
    serve({ ...question, state: "QUIZ", step: { kind: "quiz_item", item_id: "ACT-1" } } as SessionView);
    const navigate = vi.fn();
    const page = vi.fn(() => <p>chat</p>);
    render(<SessionGate inApp={() => true} navigate={navigate}>{page}</SessionGate>);
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/quiz"));
    expect(page).not.toHaveBeenCalled();
  });
});
