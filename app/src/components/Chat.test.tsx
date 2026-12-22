import { readFileSync } from "node:fs";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, httpGateway, type SessionGateway, type SessionView } from "@/lib/session-client";
import { Chat } from "./Chat";
import { fakeGateway } from "@/mocks/fakeGateway";
import en from "@strings/en.json";

const setup = (tapOnly = false) => {
  const gw = fakeGateway({ tapOnly });
  render(<Chat gateway={gw} initial={gw.initial()} />);
  return gw;
};
const tap = async (name: string | RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); };
const typeIn = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
async function toOther(typed: string) {
  await tap("In Class 12");
  await tap("Other");
  typeIn(await screen.findByLabelText(en.chat.otherLabel), typed);
  await tap(en.chat.send);
}

describe("Chat", () => {
  it("clicks through C1 to confirmation", async () => {
    setup();
    expect(screen.getByText("Question 1 of up to 12")).toBeInTheDocument();
    await tap("In Class 12");
    await tap("Commerce");
    await waitFor(() => expect(screen.getByText("Commerce", { selector: ".msg.me" })).toBeInTheDocument());
  });

  it("two options with the same value leave no stale buttons on the next step", async () => {
    const view = (slot: string, options: { value: string; label: string }[], seq: number) =>
      ({ state: "CONVERSATION", mode: "tap_only", release: "R1", step: { kind: "question", slot, text: slot, options, allow_skip: true },
        progress: { questions_used: seq, max_questions: 12 }, last_seq: seq, expires_at: "2030-01-01T00:00:00Z" }) as SessionView;
    const first = view("idea", [{ value: "not_sure", label: "Not sure yet" }, { value: "not_sure", label: "Not sure" }], 4);
    const second = view("education.marks_band", [{ value: "below_60", label: "Below 60" }, { value: "not_sure", label: "Not sure" }], 5);
    render(<Chat gateway={{ submitAnswer: vi.fn().mockResolvedValue(second) }} initial={first} />);
    await tap("Not sure yet");
    await screen.findByRole("button", { name: "Below 60" });
    const labels = Array.from(document.querySelectorAll("#dock button.opt:not(.skip)")).map((b) => b.textContent);
    expect(labels).toEqual(["Below 60", "Not sure"]);
  });

  it("tap-only hides the type-instead link and box (AC-14); normal mode shows the link", async () => {
    setup(true);
    expect(screen.queryByText(en.chat.typeInstead)).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
  it("normal mode offers Type instead", async () => {
    setup();
    await tap(en.chat.typeInstead);
    expect(screen.getByRole("textbox")).toBeInTheDocument();
  });

  it("501 characters cannot be sent", async () => {
    const gw = setup();
    await tap(en.chat.typeInstead);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "a".repeat(501) } });
    expect(screen.getByRole("button", { name: en.chat.send })).toBeDisabled();
    fireEvent.submit(screen.getByRole("textbox").closest("form")!);
    expect(gw.calls).toHaveLength(0);
    expect(screen.getByRole("alert")).toHaveTextContent(en.chat.tooLong);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "a".repeat(500) } });
    expect(screen.getByRole("button", { name: en.chat.send })).toBeEnabled();
  });

  it("Other: maths physics chemistry -> nearest-group offer as Yes/No buttons -> confirm", async () => {
    const gw = setup();
    await toOther("maths physics chemistry");
    expect(await screen.findByText(/The nearest groups are Maths–Biology and Maths–Computer Science/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yes" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "No" })).toBeInTheDocument();
    await tap("No");
    expect(await screen.findByText(en.chat.keptShort)).toBeInTheDocument();
    expect(gw.calls.at(-1)).toMatchObject({ slot: "education.group.nearest", value: "no" });
  });

  it("Other with no match: P2 wording, and the words are sent", async () => {
    const gw = setup();
    await toOther("home science");
    expect(await screen.findByText(en.chat.otherKept)).toBeInTheDocument();
    expect(gw.calls.at(-1)).toMatchObject({ input: "text", text: "home science" });
  });

  it("Other in tap-only: no text box (ADR-0005 §5), Skip only", async () => {
    const gw = setup(true);
    await tap("In Class 12");
    await tap("Other");
    await screen.findByRole("button", { name: en.chat.skip });
    expect(screen.queryByRole("textbox")).toBeNull();
    await tap(en.chat.skip);
    await waitFor(() => expect(gw.calls.at(-1)).toMatchObject({ input: "skip" }));
  });

  it("renders text as text, never HTML", async () => {
    setup();
    await tap(en.chat.typeInstead);
    typeIn(screen.getByRole("textbox"), "<b>x</b>");
    await tap(en.chat.send);
    await waitFor(() => expect(screen.getByText("<b>x</b>", { selector: ".msg.me" })).toBeInTheDocument());
    expect(document.querySelector(".msg.me b")).toBeNull();
  });

  it("never says 'teacher can look' and every button is at least 48 px (CSS)", () => {
    expect(JSON.stringify(en)).not.toMatch(/teacher can look/i);
    const css = readFileSync("src/app/globals.css", "utf8");
    expect(css).toMatch(/\.opt\{min-height:48px/);
    expect(css).toMatch(/\.btn\{[^}]*min-height:48px/);
  });
});

describe("Chat sequence, double-tap and errors", () => {
  it("starts client_seq after the server's last_seq (resume/reload never replays 1)", async () => {
    const gw = fakeGateway({ lastSeq: 4 });
    render(<Chat gateway={gw} initial={gw.initial()} />);
    await tap("In Class 12");
    await screen.findByRole("button", { name: "Commerce" });
    await tap("Commerce");
    await waitFor(() => expect(gw.calls).toHaveLength(2));
    expect(gw.calls.map((c) => c.client_seq)).toEqual([5, 6]);
  });

  it("two synchronous clicks give one call and one .msg.me", async () => {
    const gw = setup();
    const b = await screen.findByRole("button", { name: "In Class 12" });
    fireEvent.click(b);
    fireEvent.click(b);
    await waitFor(() => expect(document.querySelectorAll(".msg.me")).toHaveLength(1));
    expect(gw.calls).toHaveLength(1);
  });

  const failing = (e: ApiError): [SessionGateway, SessionView] => {
    const base = fakeGateway();
    return [{ submitAnswer: vi.fn().mockRejectedValue(e) }, base.initial()];
  };

  it("409 STATE_CONFLICT adopts details.view", async () => {
    const base = fakeGateway();
    const view = { ...base.initial(), last_seq: 7, step: { ...base.initial().step, text: "Server says this" } };
    const [gw, init] = failing(new ApiError(409, "STATE_CONFLICT", { view }));
    render(<Chat gateway={gw} initial={init} />);
    await tap("In Class 12");
    expect(await screen.findByText("Server says this")).toBeInTheDocument();
  });

  it("SEQ_GAP re-syncs to expected_seq for the retry", async () => {
    const submit = vi.fn().mockRejectedValueOnce(new ApiError(409, "SEQ_GAP", { expected_seq: 9 })).mockResolvedValue(fakeGateway().initial());
    const init = fakeGateway().initial();
    render(<Chat gateway={{ submitAnswer: submit }} initial={init} />);
    await tap("In Class 12");
    expect(await screen.findByRole("alert")).toHaveTextContent(en.chat.sendFailed);
    await tap("In Class 12");
    await waitFor(() => expect(submit).toHaveBeenCalledTimes(2));
    expect(submit.mock.calls[1][0].client_seq).toBe(9);
  });

  it.each([401, 410])("%i shows the expired/restart state", async (status) => {
    const [gw, init] = failing(new ApiError(status));
    render(<Chat gateway={gw} initial={init} />);
    await tap("In Class 12");
    expect(await screen.findByText(en.chat.expired)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: en.chat.restart })).toBeInTheDocument();
  });

  it("422 TEXT_TOO_LONG shows tooLong", async () => {
    const [gw, init] = failing(new ApiError(422, "TEXT_TOO_LONG"));
    render(<Chat gateway={gw} initial={init} />);
    await tap(en.chat.typeInstead);
    typeIn(screen.getByRole("textbox"), "hello");
    await tap(en.chat.send);
    expect(await screen.findByText(en.chat.tooLong)).toBeInTheDocument();
  });

  it("httpGateway keeps details on ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 409, json: async () => ({ error: { code: "SEQ_GAP", message: "x", details: { expected_seq: 3 } } }) }));
    await expect(httpGateway().submitAnswer({ client_seq: 1, slot: "s", input: "skip" })).rejects.toMatchObject({ status: 409, code: "SEQ_GAP", details: { expected_seq: 3 } });
    vi.unstubAllGlobals();
  });
});
