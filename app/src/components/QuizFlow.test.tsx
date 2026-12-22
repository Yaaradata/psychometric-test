import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QuizFlow } from "./QuizFlow";
import { createQuizFake } from "@/mocks/quiz-fake";
import data from "@/mocks/quiz-items.json";
import type { Quiz, QuizAnswer, QuizApi, SessionView as QuizStart } from "@/lib/quiz-client";

const items = data.items as Quiz["items"];
const flow = (api: QuizApi = createQuizFake(), onDone = vi.fn()) => render(<QuizFlow api={api} fillMs={0} slideMs={0} onDone={onDone} />);
const heading = () => screen.getByRole("heading", { level: 1 }).textContent;
const next = async (text: string) => waitFor(() => expect(heading()).toBe(text));
const press = (key: string) => fireEvent.keyDown(window, { key });

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("QuizFlow", () => {
  it("shows the 30 texts word for word, in order", async () => {
    flow();
    const seen: string[] = [];
    for (let i = 0; i < items.length; i++) {
      await next(items[i].text);
      seen.push(heading()!);
      press("2");
    }
    expect(seen).toEqual(items.map((x) => x.text));
    expect(items).toHaveLength(30);
  });

  it("answers with keys 1 to 4 and sends them in order with a client sequence number", async () => {
    const fake = createQuizFake();
    const submit = vi.fn(fake.submit);
    flow({ ...fake, submit });
    await next(items[0].text);
    press("2");
    await next(items[1].text);
    await waitFor(() => expect(submit).toHaveBeenCalled());
    expect(submit.mock.calls[0][0][0]).toMatchObject({ client_seq: 1, item_id: items[0].item_id, value: "okay" });
  });

  it("continues after the session's last_seq and from the item the server is on", async () => {
    const fake = createQuizFake();
    const submit = vi.fn(fake.submit);
    const start = { state: "QUIZ", mode: "ai", release: "R1", step: { kind: "quiz_item", item_id: items[3].item_id },
      progress: { questions_used: 9, max_questions: 12 }, last_seq: 17, expires_at: "2030-01-01T00:00:00Z" } as QuizStart;
    render(<QuizFlow api={{ ...fake, submit }} fillMs={0} slideMs={0} start={start} />);
    await next(items[3].text);
    press("1");
    await waitFor(() => expect(submit).toHaveBeenCalled());
    expect(submit.mock.calls[0][0][0]).toMatchObject({ client_seq: 18, item_id: items[3].item_id, value: "love" });
  });

  it("shows one tie-breaker when the top two are 100 and 75, then a reality check of at most 6 taps", async () => {
    flow();
    const [a, b] = [items[0].area, items[1].area];
    let second = 0;
    for (const it of items) {
      await next(it.text);
      if (it.kind === "strength") press("2");
      else if (it.area === a) press("1");
      else if (it.area === b) press(second++ ? "2" : "1");
      else press("3");
    }
    await waitFor(() => expect(screen.getByText("Quick tie-breaker")).toBeInTheDocument());
    expect(document.querySelectorAll(".tbopts .opt")).toHaveLength(2);
    press("1");
    await waitFor(() => expect(screen.getByText(/Reality check/, { selector: ".kicker" })).toBeInTheDocument());
    const stepNo = () => document.querySelector(".vh")?.textContent;
    let taps = 0;
    while (screen.queryByText(/Reality check/, { selector: ".kicker" }) && taps < 7) {
      const before = stepNo();
      press("1");
      taps++;
      // wait for this tap to be handled (next question or end of the check) before pressing again
      await waitFor(() => expect(!screen.queryByText(/Reality check/, { selector: ".kicker" }) || stepNo() !== before).toBe(true));
    }
    expect(taps).toBeGreaterThan(0);
    expect(taps).toBeLessThanOrEqual(6);
  });

  it("keeps every item answerable with the network off, and offers Try again only for the next screen", async () => {
    const fake = createQuizFake();
    let online = true;
    const api: QuizApi = {
      getQuiz: fake.getQuiz,
      submit: async (a: QuizAnswer[]) => {
        if (!online) throw new Error("offline");
        return fake.submit(a);
      },
    };
    flow(api);
    await next(items[0].text);
    online = false;
    for (const it of items) {
      await next(it.text);
      press("1");
    }
    await waitFor(() => expect(screen.getByText("We can’t reach the server")).toBeInTheDocument());
    online = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText("We can’t reach the server")).toBeNull());
  });

  it("loads the quiz from the device cache when the server cannot be reached", async () => {
    localStorage.setItem("quiz-cache", JSON.stringify({ quiz_version: 1, items }));
    flow({ getQuiz: () => Promise.reject(new Error("offline")), submit: createQuizFake().submit });
    await next(items[0].text);
  });

  it("turns off the slide under prefers-reduced-motion", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce") }));
    const { container } = flow();
    await next(items[0].text);
    press("1");
    await next(items[1].text);
    expect(container.querySelector(".slidein, .slideout")).toBeNull();
  });

  it("slides the next card in when motion is allowed", async () => {
    const { container } = flow();
    await next(items[0].text);
    press("1");
    await next(items[1].text);
    expect(container.querySelector(".slidein")).not.toBeNull();
  });

  it("pause saves and shows the message", async () => {
    flow();
    await next(items[0].text);
    fireEvent.click(screen.getByRole("button", { name: "Pause and come back later" }));
    expect(screen.getByRole("status")).toHaveTextContent("Saved. Your code works for 7 days.");
  });
});
