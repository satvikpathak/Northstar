import { expect, test } from "@playwright/test";

/**
 * The app inside a frame on the owner's portfolio site (the only outside site its CSP frame-ancestors allows), and
 * the one-click demo working there. The portfolio page is served by the test itself at the portfolio's real origin,
 * so the browser applies the same frame-ancestors check and the same third-party storage rules as on the real site.
 * Needs a stack with PUBLIC_DEMO on (see public-demo.spec.ts); E2E_BASE_URL may be the live site.
 */
const PORTFOLIO = "https://portfolio-n-lilac.vercel.app/__northstar-frame-test";
const OTHER_SITE = "https://example.org/__northstar-frame-test";

function framePage(src: string): string {
  return `<!doctype html><title>frame test</title><iframe id="app" src="${src}" style="width:1280px;height:820px;border:0"></iframe>`;
}

test.skip(({ isMobile }) => isMobile, "one viewport is enough for the frame checks");
// Against a local stack only: Chrome blocks a public page from framing localhost (Local Network Access).
test.use({ launchOptions: { args: ["--disable-features=LocalNetworkAccessChecks"] } });

test("the portfolio site can frame the app, and the one-click demo works inside the frame", async ({ page, baseURL }) => {
  await page.route(PORTFOLIO, (route) => route.fulfill({ contentType: "text/html", body: framePage(`${baseURL}/`) }));
  await page.goto(PORTFOLIO);
  const app = page.frameLocator("#app");
  const cta = app.getByRole("button", { name: "Try the demo, no sign-up" }).locator("visible=true").first();
  await expect(cta).toBeVisible();
  await cta.click();
  await expect(app.getByRole("region", { name: "Read-only demo" })).toBeVisible();
  await expect(app.getByText("Pneumonia detection from chest X-rays").locator("visible=true").first()).toBeVisible();
  if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/framed-demo.png` });
});

test("the framed demo works when the browser blocks storage in the frame (Incognito default)", async ({ page, baseURL }) => {
  await page.addInitScript(() => {
    const blocked = () => {
      throw new DOMException("The operation is insecure.", "SecurityError");
    };
    Storage.prototype.getItem = blocked;
    Storage.prototype.setItem = blocked;
    Storage.prototype.removeItem = blocked;
    // Real Chrome throws on reading window.localStorage / window.sessionStorage itself.
    Object.defineProperty(window, "localStorage", { configurable: true, get: blocked });
    Object.defineProperty(window, "sessionStorage", { configurable: true, get: blocked });
  });
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && /SecurityError|Application error/.test(m.text())) errors.push(m.text());
  });
  await page.route(PORTFOLIO, (route) => route.fulfill({ contentType: "text/html", body: framePage(`${baseURL}/`) }));
  await page.goto(PORTFOLIO);
  const app = page.frameLocator("#app");
  const cta = app.getByRole("button", { name: "Try the demo, no sign-up" }).locator("visible=true").first();
  await expect(cta).toBeVisible();
  await cta.click();
  await expect(app.getByRole("region", { name: "Read-only demo" })).toBeVisible();
  await expect(app.getByText("Pneumonia detection from chest X-rays").locator("visible=true").first()).toBeVisible();
  await expect(app.getByText(/Application error/)).toHaveCount(0);
  await expect(app.getByText(/Something went wrong/)).toHaveCount(0);
  expect(errors).toEqual([]);
  if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/framed-demo-storage-blocked.png` });
});

test("any other site is refused", async ({ page, baseURL }) => {
  const refusals: string[] = [];
  page.on("console", (m) => {
    if (/frame-ancestors/.test(m.text())) refusals.push(m.text());
  });
  await page.route(OTHER_SITE, (route) => route.fulfill({ contentType: "text/html", body: framePage(`${baseURL}/`) }));
  await page.goto(OTHER_SITE);
  await expect.poll(() => refusals.length, { timeout: 15_000 }).toBeGreaterThan(0);
  await expect(page.frameLocator("#app").getByRole("button", { name: /Try the demo/ })).toHaveCount(0);
});
