import { expect, test } from "@playwright/test";

/**
 * Command menu and jump shortcuts, in the public read-only demo (API with PUBLIC_DEMO=1, docs/TESTING.md):
 * Ctrl+K opens it, a project opens its section list, Enter navigates; Escape gives focus back; "g d" jumps to the
 * projects page; "/" typed in a text field stays a "/" (shortcuts never fire while typing). Desktop only.
 */
test("command menu and shortcuts navigate, never steal typing", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "keyboard shortcuts are a desktop feature");
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));

  await page.goto("/login");
  await page.getByRole("button", { name: /Student view/ }).click();
  await page.waitForURL(/\/dashboard$/);

  await test.step("Ctrl+K opens the menu; a project, then a section, navigates", async () => {
    const search = page.getByRole("button", { name: /Search or jump to/ }).first();
    await search.focus();
    await page.keyboard.press("Control+k");
    const dialog = page.getByRole("dialog", { name: "Command menu" });
    await expect(dialog).toBeVisible();
    await page.keyboard.type("pneumonia");
    await page.keyboard.press("Enter");
    await expect(dialog.getByPlaceholder("Jump to a section…")).toBeVisible();
    await page.keyboard.type("plan");
    await page.keyboard.press("Enter");
    await page.waitForURL(/\/projects\/\d+\/plan$/);
    await expect(dialog).toBeHidden();
  });

  await test.step("Escape closes and gives focus back", async () => {
    const search = page.getByRole("button", { name: /Search or jump to/ }).first();
    await search.click();
    await expect(page.getByRole("dialog", { name: "Command menu" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "Command menu" })).toBeHidden();
    await expect(search).toBeFocused();
  });

  await test.step("typing in a field never triggers shortcuts", async () => {
    await page.goto(page.url().replace(/\/plan$/, "/mentor"));
    const box = page.getByPlaceholder(/Ask the mentor/);
    await box.click();
    await page.keyboard.type("g d / ok");
    await expect(box).toHaveValue("g d / ok");
    await expect(page.getByRole("dialog", { name: "Command menu" })).toBeHidden();
    expect(page.url()).toMatch(/\/mentor$/);
  });

  await test.step("g then d jumps to the projects page", async () => {
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await page.keyboard.press("g");
    await page.keyboard.press("d");
    await page.waitForURL(/\/dashboard$/);
  });

  expect(problems).toEqual([]);
});
