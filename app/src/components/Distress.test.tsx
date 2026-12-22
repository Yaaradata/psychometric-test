import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Distress } from "./Distress";
import { distressView, pausedError } from "@/mocks/fake-api";
import { guardWrite } from "@/lib/paused";
import en from "@strings/en.json";

afterEach(cleanup);
const next = distressView("stress");

describe("Distress S10", () => {
  it("shows KB message and helpline, and changes with the row", () => {
    const v = distressView("stress");
    v.step.distress!.helpline_block = "Line A 111";
    const { rerender } = render(<Distress view={v} resume={vi.fn()} onView={vi.fn()} />);
    expect(screen.getByText("Line A 111")).toBeInTheDocument();
    const v2 = distressView("stress");
    v2.step.distress!.helpline_block = "Line B 222";
    rerender(<Distress view={v2} resume={vi.fn()} onView={vi.fn()} />);
    expect(screen.getByText("Line B 222")).toBeInTheDocument();
    expect(screen.queryByText("Line A 111")).toBeNull();
  });

  it("stress: nothing continues until a tap; low pick offers continue", async () => {
    const resume = vi.fn().mockResolvedValue(next);
    const onView = vi.fn();
    render(<Distress view={next} resume={resume} onView={onView} />);
    expect(resume).not.toHaveBeenCalled();
    expect(screen.queryByText(en.distress.okContinue)).toBeNull();
    fireEvent.click(screen.getByText(en.distress.levels[0]));
    fireEvent.click(screen.getByText(en.distress.okContinue));
    await waitFor(() => expect(resume).toHaveBeenCalledWith("continue"));
    await waitFor(() => expect(onView).toHaveBeenCalled());
  });

  it("stress: 'Very much' does not offer continue", () => {
    render(<Distress view={next} resume={vi.fn()} onView={vi.fn()} />);
    fireEvent.click(screen.getByText(en.distress.levels[2]));
    expect(screen.queryByText(en.distress.okContinue)).toBeNull();
  });

  it("self-harm: only Continue later, helpline and cannot-counsel line", async () => {
    const resume = vi.fn().mockResolvedValue(next);
    render(<Distress view={distressView("self_harm")} resume={resume} onView={vi.fn()} />);
    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(screen.getByText(en.distress.cannotCounsel)).toBeInTheDocument();
    expect(screen.getByText("Want to talk to someone now? Call Tele-MANAS on 14416. It is free and open 24 hours. In an emergency, call 112.")).toBeInTheDocument();
    fireEvent.click(screen.getByText(en.distress.later));
    await waitFor(() => expect(screen.getByText(en.distress.savedHeadline)).toBeInTheDocument());
    expect(resume).toHaveBeenCalledWith("later");
  });

  it("self-harm with server choices shows three distinct labels", () => {
    render(<Distress view={distressView("self_harm", ["continue", "start_fresh", "later"])} resume={vi.fn()} onView={vi.fn()} />);
    const labels = screen.getAllByRole("button").map((b) => b.textContent);
    expect(labels).toEqual([en.distress.continue, en.distress.startFresh, en.distress.later]);
    expect(new Set(labels).size).toBe(3);
  });

  it("has no presenter or demo controls", () => {
    const { container } = render(<Distress view={next} resume={vi.fn()} onView={vi.fn()} />);
    expect(container.querySelector("[data-presenter],[data-demo],.rv")).toBeNull();
    expect(container.textContent).not.toMatch(/reviewer|presenter|demo/i);
  });
});

describe("guardWrite", () => {
  it("turns 409 SESSION_PAUSED into the distress view", async () => {
    const r = await guardWrite(() => Promise.reject(pausedError(next)));
    expect(r).toEqual({ paused: true, view: next });
  });
  it("rethrows other errors and passes values through", async () => {
    expect(await guardWrite(async () => 5)).toEqual({ paused: false, value: 5 });
    await expect(guardWrite(() => Promise.reject(new Error("x")))).rejects.toThrow("x");
  });
});
