import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LandingShell } from "./LandingShell";
import en from "@strings/en.json";

describe("LandingShell", () => {
  it("renders the empty landing shell from the string file", () => {
    render(<LandingShell />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en.landing.title);
    expect(screen.getByText(en.landing.lead)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: en.landing.start })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: en.landing.resume })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: en.a11y.skipToContent })).toHaveAttribute("href", "#main");
  });
});
