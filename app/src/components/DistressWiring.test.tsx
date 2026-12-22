import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/session-client";
import { pathFor } from "@/lib/distress-route";
import { distressView } from "@/mocks/fake-api";
import { fakeGateway } from "@/mocks/fakeGateway";
import { Chat } from "./Chat";
import { DistressScreen } from "./DistressScreen";
import { SessionGate } from "./SessionGate";
import en from "@strings/en.json";

afterEach(() => vi.restoreAllMocks());
const HELPLINE = /Tele-MANAS on 14416/;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("YAA-191: S10 is shown by the pages", () => {
  it("chat: a 200 reply with the distress step shows S10 with the helpline", async () => {
    const base = fakeGateway();
    const submit = vi.fn().mockResolvedValue(distressView("stress"));
    render(<Chat gateway={{ submitAnswer: submit }} initial={base.initial()} />);
    fireEvent.click(await screen.findByRole("button", { name: "In Class 12" }));
    expect(await screen.findByText(HELPLINE)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: en.distress.headline })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "In Class 12" })).toBeNull();
  });

  it("chat: a 409 SESSION_PAUSED carrying the view shows S10", async () => {
    const base = fakeGateway();
    const submit = vi.fn().mockRejectedValue(new ApiError(409, "SESSION_PAUSED", { view: distressView("self_harm") }));
    render(<Chat gateway={{ submitAnswer: submit }} initial={base.initial()} />);
    fireEvent.click(await screen.findByRole("button", { name: "In Class 12" }));
    expect(await screen.findByText(HELPLINE)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: en.distress.later })).toBeInTheDocument();
  });

  it("any page: a paused session loads straight into S10", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(distressView("stress")));
    const page = vi.fn(() => <p>normal page</p>);
    render(<SessionGate>{page}</SessionGate>);
    expect(await screen.findByText(HELPLINE)).toBeInTheDocument();
    expect(page).not.toHaveBeenCalled();
  });

  it("resume sends the next client_seq and hands on the next view", async () => {
    const v = { ...distressView("stress"), last_seq: 6 };
    const next = { ...fakeGateway().initial(), state: "QUIZ" as const };
    const resume = vi.fn().mockResolvedValue(next);
    const onView = vi.fn();
    render(<DistressScreen view={v} resume={resume} onView={onView} />);
    fireEvent.click(screen.getByText(en.distress.levels[0]));
    fireEvent.click(screen.getByText(en.distress.okContinue));
    await waitFor(() => expect(resume).toHaveBeenCalledWith("continue", 7));
    await waitFor(() => expect(onView).toHaveBeenCalledWith(next));
    expect(pathFor(next)).toBe("/quiz");
  });
});
