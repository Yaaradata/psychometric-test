import { AdminApp } from "@/admin/AdminApp";
import { createMockApi } from "@/mocks/admin-mock";

export const metadata = { robots: { index: false, follow: false } };

// NEXT_PUBLIC_ADMIN_MOCK=1 swaps in the fake API (dev and tests). Wiring to the real API = unset it.
export default function Page() {
  return <AdminApp api={process.env.NEXT_PUBLIC_ADMIN_MOCK === "1" ? createMockApi() : undefined} />;
}
