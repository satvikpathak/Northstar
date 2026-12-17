import { expect, test, type Page } from "@playwright/test";

/**
 * The Settings page against the real API (docs/TESTING.md): reach it from the account menu, download my data,
 * delete a project I own (typed name), see the wrong-password error, then delete my account: signed out, sent to
 * the sign-in page, and the old password no longer signs in. Fails on any console error or unexpected failed
 * request (the wrong password and the refused sign-in are expected).
 */

const visible = (page: Page, text: string | RegExp) => page.getByText(text).locator("visible=true").first();

function watchForProblems(page: Page, expected: RegExp[]): string[] {
  const problems: string[] = [];
  const isExpected = (line: string) => expected.some((re) => re.test(line));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    // The browser logs every 4xx response as a console error too; the response check below decides about those.
    if (/Failed to load resource: the server responded with a status of 40[13]/.test(m.text())) return;
    problems.push(`console: ${m.text()}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  page.on("response", (r) => {
    const line = `HTTP ${r.status()} ${r.request().method()} ${r.url()}`;
    if (r.status() >= 400 && !isExpected(line)) problems.push(line);
  });
  page.on("requestfailed", (r) => {
    if (r.url().includes("_rsc=") || r.failure()?.errorText === "net::ERR_ABORTED") return;
    problems.push(`failed: ${r.method()} ${r.url()} ${r.failure()?.errorText ?? ""}`);
  });
  return problems;
}

async function openSettings(page: Page, phone: boolean) {
  // On a phone the account button is inside the menu sheet.
  if (phone) await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("button", { name: /^Account: / }).locator("visible=true").first().click();
  await page.getByRole("menuitem", { name: "Settings" }).click();
  await page.waitForURL(/\/settings$/);
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  // The phone menu closed on its own when the page changed.
  await expect(page.getByRole("button", { name: "Close menu" })).toHaveCount(0);
}

test("settings: download my data, delete a project, delete my account", async ({ page }, testInfo) => {
  const problems = watchForProblems(page, [
    /^HTTP 403 DELETE .*\/api\/account$/, // the wrong password, on purpose
    /^HTTP 401 POST .*\/api\/auth\/login$/, // signing in after the account is gone
  ]);
  const phone = testInfo.project.name === "mobile";
  const stamp = `${testInfo.project.name}-${Date.now()}`;
  const email = `e2e.settings.${stamp}@uni.edu`;
  const password = "e2e-pass-123";
  const title = `E2E settings ${stamp}`;

  await test.step("register and create a project", async () => {
    await page.goto("/register");
    await page.locator("#name").fill("E2E Settings");
    await page.locator("#email").fill(email);
    await page.locator("#password").fill(password);
    await page.locator("form button[type=submit]").click();
    await page.waitForURL(/\/dashboard/);
    await page.getByRole("button", { name: /new project/i }).locator("visible=true").first().click();
    await page.locator("#np-title").fill(title);
    await page.locator("#np-idea").fill("Live captions for lectures from sign language video, for hearing-impaired students.");
    await page.getByRole("dialog").locator("button[type=submit]").click();
    await page.waitForURL(/\/projects\/\d+$/);
    await page.waitForLoadState("networkidle");
  });

  await test.step("open Settings from the account menu", async () => {
    await openSettings(page, phone);
    // Back to the project page: the phone menu opened there must not come back.
    await page.goBack();
    await page.waitForURL(/\/projects\/\d+$/);
    await expect(page.getByRole("button", { name: "Close menu" })).toHaveCount(0);
    await page.goForward();
    await page.waitForURL(/\/settings$/);
    await expect(visible(page, email)).toBeVisible();
  });

  await test.step("download my data", async () => {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download my data" }).click(),
    ]);
    expect(download.suggestedFilename()).toBe("northstar-export.json");
    const body = Buffer.concat(await (await download.createReadStream()).toArray()).toString("utf8");
    const data = JSON.parse(body);
    expect(data.user.email).toBe(email);
    expect(data.user.password_hash).toBeUndefined();
    expect(data.projects.map((p: { project: { title: string } }) => p.project.title)).toEqual([title]);
  });

  await test.step("delete the project after typing its name", async () => {
    await page.getByRole("button", { name: `Delete project ${title}` }).click();
    const dialog = page.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Delete project" });
    await expect(confirm).toBeDisabled();
    await dialog.getByLabel("Type the project name to confirm").fill("not the name");
    await expect(confirm).toBeDisabled();
    await dialog.getByLabel("Type the project name to confirm").fill(title);
    await confirm.click();
    await expect(dialog).toHaveCount(0);
    await expect(visible(page, "You do not own any projects.")).toBeVisible();
  });

  await test.step("a wrong password is refused and says so", async () => {
    await page.getByRole("button", { name: "Delete my account" }).click();
    const dialog = page.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Delete my account" });
    await dialog.getByLabel("Your password").fill("wrong-password");
    await expect(confirm).toBeDisabled(); // the phrase is still missing
    await dialog.getByLabel(/to confirm/).fill("delete my account");
    await confirm.click();
    await expect(dialog.getByText("Password is incorrect")).toBeVisible();
  });

  await test.step("the right password deletes the account and signs out", async () => {
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Your password").fill(password);
    await dialog.getByRole("button", { name: "Delete my account" }).click();
    await page.waitForURL(/\/login/);
    await expect(visible(page, "Your account was deleted")).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem("pp_token"))).toBeNull();
  });

  await test.step("the old password no longer signs in", async () => {
    await page.locator("#email").fill(email);
    await page.locator("#password").fill(password);
    await page.locator("form button[type=submit]").click();
    await expect(visible(page, /invalid email or password/i)).toBeVisible();
  });

  await page.waitForLoadState("networkidle");
  expect(problems, problems.join("\n")).toEqual([]);
});
