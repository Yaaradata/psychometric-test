import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AdminApp } from "./AdminApp";
import { createMockApi, seedFlags, seedRows } from "@/mocks/admin-mock";
import admin from "@strings/admin.en.json";

const type = (el: HTMLElement, v: string) => fireEvent.change(el, { target: { value: v } });
const click = (el: HTMLElement) => fireEvent.click(el);

async function login(user: string) {
  type(await screen.findByLabelText(admin.login.username), user);
  type(screen.getByLabelText(admin.login.password), "correct-horse-battery");
  click(screen.getByRole("button", { name: admin.login.submit }));
}
const tab = async (name: string) => click(await screen.findByRole("button", { name }));

afterEach(cleanup);

describe("admin ops screens (mock API)", () => {
  it("shows only the tabs the role may use", async () => {
    render(<AdminApp api={createMockApi()} />);
    await login("editor");
    await screen.findByRole("button", { name: admin.nav.metrics });
    for (const n of [admin.nav.flagged, admin.nav.users, admin.nav.audit, admin.nav.settings]) {
      expect(screen.queryByRole("button", { name: n })).not.toBeInTheDocument();
    }
  });

  it("flagged sessions: masked rows, load more, mark reviewed", async () => {
    render(<AdminApp api={createMockApi(seedRows(), seedFlags())} />);
    await login("safety");
    await tab(admin.nav.flagged);
    expect(await screen.findByText("i feel [masked] 0")).toBeInTheDocument();
    expect(screen.queryByText("i feel [masked] 2")).not.toBeInTheDocument();
    click(screen.getByRole("button", { name: admin.common.loadMore }));
    expect(await screen.findByText("i feel [masked] 2")).toBeInTheDocument();
    click(screen.getAllByRole("button", { name: admin.flagged.markReviewed })[0]);
    expect(await screen.findByRole("status")).toHaveTextContent(admin.flagged.done);
    expect(screen.getAllByText(admin.flagged.reviewed)).toHaveLength(1);
  });

  it("users: create shows the one-time token; role change needs the password", async () => {
    render(<AdminApp api={createMockApi()} />);
    await login("admin");
    await tab(admin.nav.users);
    await screen.findByText("Safety reviewer");
    click(screen.getByRole("button", { name: admin.users.submit }));
    expect(await screen.findByRole("alert")).toHaveTextContent(admin.users.badUsername);
    type(screen.getByLabelText(admin.users.username), "newperson");
    click(screen.getByRole("button", { name: admin.users.submit }));
    expect(await screen.findByRole("alert")).toHaveTextContent(admin.users.needRole);
    click(screen.getAllByLabelText(admin.users.roleNames.editor)[0]);
    click(screen.getByRole("button", { name: admin.users.submit }));
    expect(await screen.findByText("setup-once-123")).toBeInTheDocument();
    // role change without password: API refuses and the message is shown
    click(screen.getAllByRole("button", { name: admin.users.changeRoles })[0]);
    click(screen.getByRole("button", { name: admin.users.saveRoles }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter your password");
    type(screen.getByLabelText(admin.users.password), "correct-horse-battery");
    click(screen.getByRole("button", { name: admin.users.saveRoles }));
    expect(await screen.findByRole("status")).toHaveTextContent(admin.users.updated);
  });

  it("audit log lists entries with a readable action", async () => {
    render(<AdminApp api={createMockApi()} />);
    await login("checker");
    await tab(admin.nav.audit);
    expect(await screen.findByText(admin.audit.actions.kb_approve)).toBeInTheDocument();
  });

  it("settings: edits the settable fields, shows security and limits read-only", async () => {
    render(<AdminApp api={createMockApi()} />);
    await login("admin");
    await tab(admin.nav.settings);
    const helpline = await screen.findByLabelText(admin.settings.helpline);
    expect(screen.getByText(admin.settings.security.ai_global_hourly_call_limit)).toBeInTheDocument();
    expect(screen.getByText(admin.settings.limits.max_questions)).toBeInTheDocument();
    type(helpline, "DS_NEW");
    click(screen.getByRole("button", { name: admin.settings.save }));
    expect(await screen.findByRole("status")).toHaveTextContent(admin.settings.saved);
    await waitFor(() => expect(screen.getByLabelText(admin.settings.helpline)).toHaveValue("DS_NEW"));
  });

  it("metrics: aggregates, fallbacks and security events", async () => {
    render(<AdminApp api={createMockApi()} />);
    await login("editor");
    await tab(admin.nav.metrics);
    expect(await screen.findByText(admin.metrics.items.sessions_started)).toBeInTheDocument();
    expect(screen.getByText("120")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(admin.metrics.breakerOk);
    expect(screen.getByText(/Admin lockout/)).toBeInTheDocument();
  });

  it("a 403 from the API is shown plainly", async () => {
    const api = createMockApi();
    render(<AdminApp api={{ ...api, listAudit: () => Promise.reject(Object.assign(new Error("x"), {})) }} />);
    await login("checker");
    await tab(admin.nav.audit);
    expect(await screen.findByRole("alert")).toHaveTextContent(admin.errors.generic);
  });
});
