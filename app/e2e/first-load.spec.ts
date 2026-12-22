import { expect, test } from "@playwright/test";
import { stubApi } from "./screens";

// AC-50: the first load of the landing page is under 1 MB (everything the browser downloads, as sent on the wire).
test("first load of / is under 1 MB and calls no outside host", async ({ page, baseURL }) => {
  let bytes = 0;
  const hosts = new Set<string>();
  page.on("requestfinished", async (req) => {
    const sizes = await req.sizes().catch(() => null);
    if (sizes) bytes += sizes.responseBodySize + sizes.responseHeadersSize;
    hosts.add(new URL(req.url()).host);
  });
  await stubApi(page, { name: "landing", path: "/" });
  await page.goto("/", { waitUntil: "networkidle" });
  const kb = Math.round(bytes / 1024);
  console.log(`first load: ${kb} KB over ${hosts.size} host(s)`);
  expect(bytes, `first load was ${kb} KB`).toBeLessThan(1024 * 1024);
  expect([...hosts], "no host other than the app's own").toEqual([new URL(baseURL!).host]);
});
