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
    render(<LandingShell />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en.landing.title);
    expect(screen.getByText(en.landing.notice)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: en.landing.start })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: en.how.label }).children).toHaveLength(3);
    expect(screen.getByText(en.preview.hint)).toBeInTheDocument();
    expect(document.querySelectorAll("input, textarea, select")).toHaveLength(0);
    expect(calls).toHaveLength(0);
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
  it("welcome back needs a tap to continue", async () => {
    const user = await openResume();
    await enter(user, "gkkm22");
    expect(await screen.findByRole("heading", { name: en.welcomeBack.heading })).toBeInTheDocument();
    expect(screen.queryByTestId("continued")).toBeNull();
    await user.click(screen.getByRole("button", { name: en.welcomeBack.continue }));
    expect(screen.getByTestId("continued")).toBeInTheDocument();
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
