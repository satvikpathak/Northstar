import { expect, test, type Page } from "@playwright/test";

/**
 * Core student journey against the real API running with LLM_FAKE=1:
 * register -> create a project -> mentor delegates to the Scope Refiner -> accept the scope ->
 * plan milestones -> accept the plan (Gantt) -> download the calendar -> submit a text update ->
 * the reviewer's report renders. Fails on any console error or failed request.
 */

const visible = (page: Page, text: string | RegExp) => page.getByText(text).locator("visible=true").first();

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
    // Next.js cancels router prefetches when the page navigates; those are not app failures.
    if (r.url().includes("_rsc=")) return;
    // A request the page cancels itself (a query whose component unmounted on navigation, e.g. the trained-model
    // predictions on the Scope page) is not a failure; HTTP errors are still caught above.
    if (r.failure()?.errorText === "net::ERR_ABORTED") return;
    problems.push(`failed: ${r.method()} ${r.url()} ${r.failure()?.errorText ?? ""}`);
  });
  return problems;
}

test("student happy path with the fake model", async ({ page }, testInfo) => {
  const problems = watchForProblems(page);
  const stamp = `${testInfo.project.name}-${Date.now()}`;

  await test.step("register a new student", async () => {
    await page.goto("/register");
    await page.locator("#name").fill("E2E Student");
    await page.locator("#email").fill(`e2e.${stamp}@uni.edu`);
    await page.locator("#password").fill("e2e-pass-123");
    await page.locator("form button[type=submit]").click();
    await page.waitForURL(/\/dashboard/);
    await expect(visible(page, /no projects yet/i)).toBeVisible();
  });

  await test.step("create a project", async () => {
    await page.getByRole("button", { name: /new project/i }).locator("visible=true").first().click();
    await page.locator("#np-title").fill(`E2E captions ${stamp}`);
    await page.locator("#np-idea").fill("Live captions for lectures from sign language video, for hearing-impaired students.");
    const iso = (d: Date) => d.toISOString().slice(0, 10);
    await page.locator("#np-start").fill(iso(new Date()));
    await page.locator("#np-deadline").fill(iso(new Date(Date.now() + 100 * 86_400_000)));
    await page.getByRole("dialog").locator("button[type=submit]").click();
    await page.waitForURL(/\/projects\/\d+$/);
    // Let the new project page finish its own API reads: the next step's page.goto would otherwise abort them
    // (a document navigation cancels in-flight fetches), which the problem watcher reports as a failed request.
    await page.waitForLoadState("networkidle");
  });
  const projectUrl = page.url();

  await test.step("mentor delegates to the Scope Refiner and proposes a scope", async () => {
    await page.goto(`${projectUrl}/mentor`);
    await page.locator("#mentor-input").fill("Please refine our project scope");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(visible(page, /Delegated to/)).toBeVisible();
    await expect(visible(page, /scope proposal #\d+/i)).toBeVisible();
    await expect(visible(page, /proposal is waiting for you/i)).toBeVisible();
    // Leaving the page mid-stream would cancel the run: wait until it has finished.
    await expect(page.getByRole("button", { name: "Stop generating" })).toHaveCount(0);
    await page.getByRole("button", { name: /^Accept$/ }).locator("visible=true").first().click();
    await expect(visible(page, "Accepted")).toBeVisible();
    await page.goto(`${projectUrl}/scope`);
    await expect(visible(page, /needs a narrow, testable goal/i)).toBeVisible();
  });

  await test.step("planner proposes milestones; accepting renders the Gantt", async () => {
    await page.goto(`${projectUrl}/plan`);
    await page.getByRole("button", { name: /plan milestones/i }).locator("visible=true").first().click();
    await expect(visible(page, /plan proposal #\d+/i)).toBeVisible();
    await expect(visible(page, /Milestone Planner finished/i)).toBeVisible();
    await page.getByRole("button", { name: /^Accept$/ }).locator("visible=true").first().click();
    await expect(visible(page, "Accepted")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(visible(page, "Baseline model")).toBeVisible();
    await expect(visible(page, /critical path M1/i)).toBeVisible();
  });

  await test.step("download the plan as .ics", async () => {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /download \.ics/i }).click(),
    ]);
    const body = await (await download.createReadStream()).toArray();
    const ics = Buffer.concat(body).toString("utf8");
    expect(ics).toContain("BEGIN:VCALENDAR");
    expect(ics.match(/BEGIN:VEVENT/g)?.length).toBe(5);
  });

  await test.step("submit a text update; the review report renders", async () => {
    await page.goto(`${projectUrl}/reviews`);
    await page.getByRole("tab", { name: /text/i }).click();
    await page
      .locator("#sub-text")
      .fill("Problem: live captions for sign language. This week we cleaned the dataset, trained a baseline at 81% accuracy and drafted the demo UI.");
    await page.locator("form button[type=submit]").last().click();
    await page.waitForURL(/\/reviews\/\d+$/, { timeout: 60_000 });
    await expect(visible(page, "Needs work")).toBeVisible();
    await expect(visible(page, /Checklist items/i)).toBeVisible();
  });

  await test.step("activity lists the runs, including the delegated one", async () => {
    await page.goto(`${projectUrl}/activity`);
    await expect(visible(page, "Scope Refiner")).toBeVisible();
    await expect(visible(page, "Progress Reviewer")).toBeVisible();
  });

  await page.waitForLoadState("networkidle");
  expect(problems, problems.join("\n")).toEqual([]);
});
