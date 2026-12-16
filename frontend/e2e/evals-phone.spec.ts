import { expect, test } from "@playwright/test";

/**
 * The ML evaluation page (/evals, also reached from the old /models link) on a phone: long run-file paths
 * such as training/runs/<model>/<run>/MODEL_CARD.md must wrap, so the page never scrolls sideways.
 */
// Measured in the desktop project at phone widths, like landing-scroll.spec.ts: with isMobile, Chromium widens the
// layout viewport to fit the content, which hides exactly the overflow this test looks for.
test.skip(({ isMobile }) => isMobile, "one run covers every size");

for (const width of [360, 390]) {
  test(`/evals does not scroll sideways at ${width} px`, async ({ page }, testInfo) => {
    const stamp = `${testInfo.project.name}-${width}-${Date.now()}`;
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/register");
    await page.locator("#name").fill("E2E Phone");
    await page.locator("#email").fill(`e2e.${stamp}@uni.edu`);
    await page.locator("#password").fill("e2e-pass-123");
    await page.locator("form button[type=submit]").click();
    await page.waitForURL(/\/dashboard/);

    await page.goto("/evals");
    await expect(page.getByText(/MODEL_CARD\.md/).locator("visible=true").first()).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, "page width beyond the screen, px").toBeLessThanOrEqual(0);
  });
}
