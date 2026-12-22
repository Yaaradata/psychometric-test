import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { ReportFlow } from "./ReportFlow";
import { ReportView } from "./ReportView";
import { createMockReportApi, divyaReport } from "@/mocks/report";
import { strings } from "@/lib/strings";
import fs from "node:fs";
import path from "node:path";

const wordCount = (s: string) => s.trim().split(/\s+/).filter(Boolean).length;

describe("S8 then S9", () => {
  it("shows the building screen, then Divya's report with all 7 parts and her golden titles", async () => {
    render(<ReportFlow api={createMockReportApi({}, 5)} />);
    expect(screen.getByRole("heading", { name: strings.building.title })).toBeInTheDocument();
    await screen.findByRole("heading", { level: 1, name: /Doctor \(MBBS\)/ });
    for (const part of Object.values(divyaReport.parts)) {
      expect(screen.getByText(part!.text)).toBeInTheDocument();
    }
    expect(screen.getAllByText("Dentist (BDS)").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Counsellor / psychologist").length).toBeGreaterThan(0);
  });

  it("falls back to the saved report when the build call fails, and offers retry when both fail", async () => {
    const good = createMockReportApi({}, 0);
    render(<ReportFlow api={{ ...good, build: () => Promise.reject(new Error("x")) }} />);
    await screen.findByRole("heading", { level: 1, name: /Doctor/ });
    const bad = { ...good, build: () => Promise.reject(new Error("x")), get: () => Promise.reject(new Error("x")) };
    render(<ReportFlow api={bad} />);
    expect(await screen.findByRole("button", { name: strings.report.retry })).toBeInTheDocument();
  });
});

describe("S9 report", () => {
  it("AC-48: saves both ratings", async () => {
    const api = createMockReportApi({}, 0);
    const rate = vi.spyOn(api, "rate");
    render(<ReportView report={divyaReport} api={api} />);
    const a = screen.getByRole("group", { name: strings.report.soundsLike });
    const b = screen.getByRole("group", { name: strings.report.clarityAfter });
    fireEvent.click(within(a).getByRole("button", { name: "4" }));
    fireEvent.click(within(b).getByRole("button", { name: "5" }));
    await waitFor(() => expect(rate).toHaveBeenCalledTimes(2));
    expect(rate).toHaveBeenCalledWith("sounds_like_you", 4);
    expect(rate).toHaveBeenCalledWith("clarity_after", 5);
    expect((await api.get()).ratings).toMatchObject({ sounds_like_you: 4, clarity_after: 5 });
    expect(within(a).getByRole("button", { name: "4" })).toHaveAttribute("aria-pressed", "true");
  });

  it("AC-49: shows the nudge and still shows all 7 parts", async () => {
    const api = createMockReportApi({}, 0);
    const spy = vi.spyOn(api, "nudge");
    render(<ReportView report={{ ...divyaReport, nudge: true }} api={api} />);
    for (const part of Object.values(divyaReport.parts)) expect(screen.getByText(part!.text)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: strings.report.nudgeButton }));
    await waitFor(() => expect(spy).toHaveBeenCalled());
  });

  it("hides the nudge when the API does not ask for it", () => {
    render(<ReportView report={divyaReport} api={createMockReportApi()} />);
    expect(screen.queryByRole("button", { name: strings.report.nudgeButton })).toBeNull();
  });

  it("puts the exam marker on every exam step and prints the one footnote", () => {
    const { container } = render(<ReportView report={divyaReport} api={createMockReportApi()} />);
    const exam = [divyaReport.pathways!.main, ...divyaReport.pathways!.alternatives].flatMap((p) => p.steps).filter((s) => s.exam_dates);
    expect(exam.length).toBeGreaterThan(0);
    const track = container.querySelectorAll(".track .stbtn .dag");
    expect(track.length).toBe(exam.length);
    expect(container.querySelectorAll("#fn").length).toBe(1);
    expect(container.querySelector("#fn")).toHaveTextContent(strings.report.examFootnote);
  });

  it("steps open on tap", () => {
    render(<ReportView report={divyaReport} api={createMockReportApi()} />);
    const btn = screen.getAllByRole("button", { name: /Entrance exam/ })[0];
    expect(btn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(btn);
    expect(btn).toHaveAttribute("aria-expanded", "true");
  });

  it("AC-50: the seven parts are at most 450 words", () => {
    const words = Object.values(divyaReport.parts).reduce((n, p) => n + wordCount(p!.text), 0);
    expect(words).toBeLessThanOrEqual(450);
  });

  it("renders API text as text, never as HTML", () => {
    const evil = "<img src=x onerror=alert(1)><script>alert(2)</script>";
    const r = { ...divyaReport, questions: [evil], parts: { ...divyaReport.parts, part1: { title: "t", text: evil } } };
    const { container } = render(<ReportView report={r} api={createMockReportApi()} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getAllByText(evil).length).toBe(2);
  });

  it("shows only the last 2 characters of the code in the reminder", () => {
    render(<ReportView report={divyaReport} api={createMockReportApi()} />);
    fireEvent.click(screen.getByRole("button", { name: strings.report.yourCode }));
    expect(screen.getByText("7K")).toBeInTheDocument();
  });

  it("print: save-as-PDF calls print, and buttons and the header are hidden in A4 print CSS", () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    render(<ReportView report={divyaReport} api={createMockReportApi()} />);
    fireEvent.click(screen.getByRole("button", { name: strings.report.savePdf }));
    expect(print).toHaveBeenCalled();
    const css = fs.readFileSync(path.join(__dirname, "../../app/report.css"), "utf8");
    const printCss = css.slice(css.indexOf("@media print"));
    expect(printCss).toMatch(/size:A4/);
    expect(printCss).toMatch(/\.btn[^}]*display:none/);
    expect(printCss).toMatch(/\.noprint[^}]*display:none/);
    expect(printCss).toMatch(/\.detail\[hidden\]\{display:block/);
  });
});
