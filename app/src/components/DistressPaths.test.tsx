import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QuizFlow } from "./QuizFlow";
import { ReportFlow } from "./report/ReportFlow";
import { createConfirmApi } from "@/lib/confirm-api";
import { createMockReportApi, divyaReport } from "@/mocks/report";
import { distressView, pausedError } from "@/mocks/fake-api";
import type { QuizApi } from "@/lib/quiz-client";
import en from "@strings/en.json";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("S10 on the check, quiz and report calls", () => {
  it("check: 409 SESSION_PAUSED from confirm reports the S10 view", async () => {
    const v = distressView("stress");
    const e = pausedError(v);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 409, statusText: "Conflict", json: async () => e.body }));
    const seen = vi.fn();
    await expect(createConfirmApi(0, seen).done()).rejects.toBeTruthy();
    expect(seen).toHaveBeenCalledWith(v);
  });

  it("quiz: a distress answer shows S10", async () => {
    const api: QuizApi = {
      getQuiz: async () => ({ items: [{ item_id: "q1", kind: "strength", text: "Q1", options: [{ value: "a", label: "A" }] }] }) as never,
      submit: vi.fn().mockResolvedValue(distressView("stress")),
    };
    render(<QuizFlow api={api} fillMs={0} slideMs={0} />);
    fireEvent.click(await screen.findByText("A"));
    await screen.findByRole("heading", { name: en.distress.headline });
  });

  it("report: a distress nudge shows S10 instead of routing on", async () => {
    const api = { ...createMockReportApi({}, 0), build: async () => ({ ...divyaReport, nudge: true }), nudge: vi.fn().mockResolvedValue(distressView("self_harm")) };
    const onNudge = vi.fn();
    render(<ReportFlow api={api} onNudge={onNudge} />);
    fireEvent.click(await screen.findByRole("button", { name: en.report.nudgeButton }));
    await screen.findByRole("heading", { name: en.distress.headline });
    expect(onNudge).not.toHaveBeenCalled();
  });
});
