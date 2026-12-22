"use client";
import { AdminApp } from "./AdminApp";
import { createMockApi } from "@/mocks/admin-mock";

/** Dev/test only: the admin UI on the fake API. Never reachable in a production build (see app/admin/page.tsx). */
export function MockAdminApp() {
  return <AdminApp api={createMockApi()} />;
}
