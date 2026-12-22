import { AdminApp } from "@/admin/AdminApp";

export const metadata = { robots: { index: false, follow: false } };

// NEXT_PUBLIC_ADMIN_MOCK=1 swaps in the fake API, but only outside production builds.
// NODE_ENV is inlined at build time, so in production the dynamic import is dead code
// and the mock never enters the bundle (checked in tests/build.test.ts).
export default async function Page() {
  if (process.env.NODE_ENV !== "production" && process.env.NEXT_PUBLIC_ADMIN_MOCK === "1") {
    const { MockAdminApp } = await import("@/admin/MockAdminApp");
    return <MockAdminApp />;
  }
  return <AdminApp />;
}
