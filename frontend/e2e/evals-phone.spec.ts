import { expect, test } from "@playwright/test";

/**
 * The ML evaluation page (/evals, also reached from the old /models link) on a phone: long run-file paths
 * such as training/runs/<model>/<run>/MODEL_CARD.md must wrap, so the page never scrolls sideways.
 */
// Measured in the desktop project at phone widths, like landing-scroll.spec.ts: with isMobile, Chromium widens the
// layout viewport to fit the content, which hides exactly the overflow this test looks for.
test.skip(({ isMobile }) => isMobile, "one run covers every size");

test("/evals does not scroll sideways at 360 and 390 px", async ({ page }, testInfo) => {
  // one sign-up per run (the API allows 5 per IP per hour; happy-path uses two)
  await page.goto("/register");
  await page.locator("#name").fill("E2E Phone");
  await page.locator("#email").fill(`e2e.phone.${testInfo.project.name}-${Date.now()}@uni.edu`);
  await page.locator("#password").fill("e2e-pass-123");
  await page.locator("form button[type=submit]").click();
  await page.waitForURL(/\/dashboard/);

  for (const width of [360, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/evals");
    // both queries have rendered: the eval tables and the trained-models card with the long paths
    await expect(page.getByText("Dataset and paper reranking").locator("visible=true").first()).toBeVisible();
    await expect(page.getByText(/MODEL_CARD\.md/).locator("visible=true").first()).toBeVisible();
    await expect(page.getByText(/temperature scaling\. Every number/).first()).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `page width beyond a ${width} px screen, px`).toBeLessThanOrEqual(0);
  }
});
