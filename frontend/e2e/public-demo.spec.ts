import { expect, test, type Page } from "@playwright/test";

/**
 * The public read-only demo against the real API started with PUBLIC_DEMO=1 (docs/TESTING.md): one click on the
 * landing page opens the demo with no sign-up, the demo bar explains it, write controls are disabled and say why,
 * the mentor replays a recorded run, the faculty view shows the demo project, and Exit demo signs out. Fails on
 * any console error or failed request. Screenshots go to E2E_SHOTS (when set).
 */

const shots = process.env.E2E_SHOTS;

async function shot(page: Page, name: string, project: string) {
  if (shots) await page.screenshot({ path: `${shots}/${project}-${name}.png`, fullPage: false });
}

function watchForProblems(page: Page): string[] {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") problems.push(`console: ${m.text()}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("response", (r) => {
    if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.request().method()} ${r.url()}`);
  });
  page.on("requestfailed", (r) => {
    if (r.url().includes("_rsc=") || r.failure()?.errorText === "net::ERR_ABORTED") return;
    problems.push(`failed: ${r.method()} ${r.url()} ${r.failure()?.errorText ?? ""}`);
  });
  return problems;
}

test("public demo: one click in, read-only, recorded runs, faculty view, exit", async ({ page }, testInfo) => {
  const problems = watchForProblems(page);
  const name = testInfo.project.name;

  await test.step("one click from the landing page, no sign-up", async () => {
    await page.goto("/");
    const cta = page.getByRole("button", { name: "Try the demo, no sign-up" }).locator("visible=true").first();
    await expect(cta).toBeVisible();
    await page.waitForTimeout(9000); // let the intro animation settle before the screenshot
    await shot(page, "1-landing", name);
    await cta.click();
    await page.waitForURL(/\/dashboard$/);
    await expect(page.getByRole("region", { name: "Read-only demo" })).toContainText("You're viewing a read-only demo");
    await expect(page.getByText("Pneumonia detection from chest X-rays").locator("visible=true").first()).toBeVisible();
    await shot(page, "2-dashboard", name);
  });

  await test.step("write controls are disabled and explained", async () => {
    const create = page.getByRole("button", { name: "New project" });
    await expect(create).toBeDisabled();
    await expect(page.locator('span[title^="Read-only demo"]').first()).toBeVisible();
  });

  await test.step("the mentor replays a recorded run", async () => {
    await page.getByText("Pneumonia detection from chest X-rays").locator("visible=true").first().click();
    await page.waitForURL(/\/projects\/\d+$/);
    await expect(page.getByRole("button", { name: /Duplicate project/ })).toBeDisabled();
    await shot(page, "3-project", name);
    await page.goto(page.url() + "/mentor");
    await page.getByPlaceholder("Ask the mentor anything about your project…").fill("How should we start?");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.getByRole("note").filter({ hasText: "this replay costs nothing" }).first()).toBeVisible();
    await expect(page.getByRole("note").filter({ hasText: "This is the read-only demo" }).first()).toBeVisible();
    await shot(page, "4-recorded-run", name);
  });

  await test.step("switch to the faculty view", async () => {
    await page.getByRole("button", { name: "Faculty view" }).locator("visible=true").first().click();
    await page.waitForURL(/\/faculty$/);
    await expect(page.locator("main").getByText("Pneumonia detection from chest X-rays").locator("visible=true").first()).toBeVisible();
    await shot(page, "5-faculty", name);
  });

  await test.step("exit the demo", async () => {
    await page.getByRole("button", { name: "Exit demo" }).locator("visible=true").first().click();
    await page.waitForURL((u) => u.pathname === "/");
    await expect(page.getByRole("region", { name: "Read-only demo" })).toHaveCount(0);
  });

  await test.step("the sign-in page offers both views", async () => {
    await page.goto("/login");
    await expect(page.getByRole("button", { name: /Student view/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Faculty view/ })).toBeVisible();
    await shot(page, "6-login", name);
  });

  expect(problems).toEqual([]);
});
