import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LandingShell } from "./LandingShell";
import { checkCode, normalizeCode } from "@/lib/resume-code";
import en from "@strings/en.json";

const calls: string[] = [];
beforeEach(() => {
  calls.length = 0;
  process.env.NEXT_PUBLIC_API_MOCK = "1";
  vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => {
    calls.push(String(u));
    return new Response("{}");
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

async function openResume() {
  const user = userEvent.setup();
  render(<LandingShell />);
  await user.click(screen.getByRole("button", { name: en.landing.haveCode }));
  return user;
}
async function enter(user: ReturnType<typeof userEvent.setup>, code: string) {
  await user.type(screen.getByLabelText(en.resume.inputLabel), code);
  await user.click(screen.getByRole("button", { name: en.resume.submit }));
}

describe("landing (S1)", () => {
  it("shows notice, Start, I have a code, how it works and preview, asks no personal field, calls nothing", () => {
    process.env.NEXT_PUBLIC_API_MOCK = "0"; // real client: any call would hit the fetch spy
    render(<LandingShell />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en.landing.title);
    expect(screen.getByText(en.landing.notice)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: en.landing.start })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: en.how.label }).children).toHaveLength(3);
    expect(screen.getByText(en.preview.hint)).toBeInTheDocument();
    expect(document.querySelectorAll("input, textarea, select")).toHaveLength(0);
    expect(calls).toHaveLength(0);
  });
  it("fails the no-calls check if the real client is used (guard for the test itself)", async () => {
    process.env.NEXT_PUBLIC_API_MOCK = "0";
    const { getApi } = await import("@/lib/session-api");
    await (await getApi()).createSession().catch(() => null);
    expect(calls).toEqual(["/api/sessions"]);
  });
  it("Start shows the resume code, Copy confirms, then Continue moves on to the chat", async () => {
    const navigate = vi.fn();
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    render(<LandingShell navigate={navigate} />);
    await user.click(screen.getByRole("button", { name: en.landing.start }));
    expect(await screen.findByTestId("resume-code")).toHaveTextContent("GKKM22");
    expect(screen.getByText(en.started.codeLabel)).toBeInTheDocument();
    expect(navigate).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: en.started.copy }));
    expect(writeText).toHaveBeenCalledWith("GKKM22");
    expect(await screen.findByRole("status")).toHaveTextContent(en.started.copied);
    await user.click(screen.getByRole("button", { name: en.started.continue }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/chat"));
    expect(navigate).toHaveBeenCalledTimes(1);
  });
  it("says so when the clipboard is not available", async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    render(<LandingShell navigate={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: en.landing.start }));
    await user.click(await screen.findByRole("button", { name: en.started.copy }));
    expect(await screen.findByRole("status")).toHaveTextContent(en.started.copyFailed);
  });
  it("opens a how-it-works panel on tap", async () => {
    const user = userEvent.setup();
    render(<LandingShell />);
    await user.click(screen.getAllByRole("button", { name: /^How it works, step 2/ })[0]);
    expect(screen.getByText(en.how.steps[1].text)).toBeVisible();
  });
});

describe("resume code (S2)", () => {
  it("rejects short and look-alike codes without calling the API", async () => {
    const user = await openResume();
    await enter(user, "ABC");
    expect(screen.getByText(en.resume.tooShort)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(en.resume.inputLabel));
    await enter(user, "ABCDO1");
    expect(screen.getByText(en.resume.badChars)).toBeInTheDocument();
  });
  it("local code check makes no API call", async () => {
    process.env.NEXT_PUBLIC_API_MOCK = "0";
    const user = await openResume();
    await enter(user, "ABC");
    await enter(user, "ABCDO1");
    expect(calls).toHaveLength(0);
  });
  it("accepts a pasted code that contains a space", async () => {
    const user = await openResume();
    await user.click(screen.getByLabelText(en.resume.inputLabel));
    await user.paste("GKK M22");
    await user.click(screen.getByRole("button", { name: en.resume.submit }));
    expect(await screen.findByRole("heading", { name: en.welcomeBack.heading })).toBeInTheDocument();
  });
  it("shows not found, lockout and expired", async () => {
    let user = await openResume();
    await enter(user, "ZZZZZZ");
    expect(await screen.findByText(en.resume.notFound)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(en.resume.inputLabel));
    await enter(user, "wtrs22");
    expect(await screen.findByText(en.resume.locked)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(en.resume.inputLabel));
    await enter(user, "EXPR22");
    expect(await screen.findByRole("heading", { name: en.expired.heading })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: en.expired.startFresh }));
    expect(screen.getByRole("button", { name: en.landing.start })).toBeInTheDocument();
    user = userEvent.setup();
  });
  it("welcome back calls continue only after the tap, exactly once", async () => {
    const { fakeApi } = await import("@/mocks/session-fake");
    const spy = vi.spyOn(fakeApi, "continueSession");
    const user = await openResume();
    await enter(user, "gkkm22");
    expect(await screen.findByRole("heading", { name: en.welcomeBack.heading })).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
    expect(screen.queryByTestId("continued")).toBeNull();
    await user.click(screen.getByRole("button", { name: en.welcomeBack.continue }));
    expect(await screen.findByTestId("continued")).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(1);
  });
  it("after Continue the student goes to the page for the session's state", async () => {
    const navigate = vi.fn();
    const user = userEvent.setup();
    render(<LandingShell navigate={navigate} />);
    await user.click(screen.getByRole("button", { name: en.landing.haveCode }));
    await enter(user, "gkkm22");
    await user.click(await screen.findByRole("button", { name: en.welcomeBack.continue }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/quiz")); // the fake session is in QUIZ
  });
  it("continue 410 shows the expired screen; 409 shows a message and stays", async () => {
    const { fakeApi } = await import("@/mocks/session-fake");
    const { ApiError } = await import("@/lib/session-api");
    const spy = vi.spyOn(fakeApi, "continueSession").mockRejectedValueOnce(new ApiError(409, "STATE_CONFLICT"));
    const user = await openResume();
    await enter(user, "gkkm22");
    await user.click(await screen.findByRole("button", { name: en.welcomeBack.continue }));
    expect(await screen.findByText(en.welcomeBack.continueError)).toBeInTheDocument();
    spy.mockRejectedValueOnce(new ApiError(410, "SESSION_EXPIRED"));
    await user.click(screen.getByRole("button", { name: en.welcomeBack.continue }));
    expect(await screen.findByRole("heading", { name: en.expired.heading })).toBeInTheDocument();
  });
  it("Start fresh failing shows an error, keeps S11 and does not clear storage", async () => {
    const { fakeApi } = await import("@/mocks/session-fake");
    const { ApiError } = await import("@/lib/session-api");
    vi.spyOn(fakeApi, "forgetMySession").mockRejectedValueOnce(new ApiError(0, "NETWORK"));
    localStorage.setItem("code", "GKKM22");
    const user = await openResume();
    await enter(user, "gkkm22");
    await user.click(await screen.findByRole("button", { name: en.welcomeBack.startFresh }));
    expect(await screen.findByText(en.welcomeBack.startFreshError)).toBeInTheDocument();
    expect(localStorage.getItem("code")).toBe("GKKM22");
  });
});

describe("New student", () => {
  it("asks to confirm, then clears storage", async () => {
    localStorage.setItem("code", "GKKM22");
    const user = userEvent.setup();
    render(<LandingShell />);
    await user.click(screen.getByRole("button", { name: en.newStudent.button }));
    expect(screen.getByText(en.newStudent.confirm)).toBeInTheDocument();
    expect(localStorage.getItem("code")).toBe("GKKM22");
    await user.click(screen.getByRole("button", { name: en.newStudent.yes }));
    await waitFor(() => expect(localStorage.length).toBe(0));
    expect(await screen.findByText(en.newStudent.done)).toBeInTheDocument();
  });
  it("moves focus into the confirm dialog", async () => {
    const user = userEvent.setup();
    render(<LandingShell />);
    await user.click(screen.getByRole("button", { name: en.newStudent.button }));
    expect(screen.getByRole("alertdialog")).toHaveFocus();
  });
  it("real client treats 401 on DELETE like 204", async () => {
    process.env.NEXT_PUBLIC_API_MOCK = "0";
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "UNAUTHENTICATED", message: "x" } }), { status: 401 }));
    const { realApi } = await import("@/lib/session-api");
    await expect(realApi.forgetMySession()).resolves.toBeUndefined();
  });
});

describe("code helpers", () => {
  it("normalizes and checks", () => {
    expect(normalizeCode(" ab cd 23 ")).toBe("ABCD23");
    expect(checkCode("ABCD23")).toBe("ok");
    expect(checkCode("ABCD2")).toBe("tooShort");
    expect(checkCode("ABCD20")).toBe("badChars");
  });
});
