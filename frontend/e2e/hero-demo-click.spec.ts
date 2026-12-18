import { expect, test } from "@playwright/test";

/**
 * The hero's "Try the demo, no sign-up" button works as soon as it is visible: it fades in near the end of the
 * particle intro, and a click then must open the read-only demo (it used to stay inert until the whole intro
 * timeline ended, about a second later, so the first click did nothing). Needs the API with PUBLIC_DEMO=1
 * (docs/TESTING.md). Runs at three sizes; only in the desktop project, which sets its own viewports here.
 */

const SIZES = [
  { width: 1440, height: 900, mobile: false },
  { width: 1280, height: 720, mobile: false },
  { width: 390, height: 844, mobile: true },
];

for (const size of SIZES) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: { width: size.width, height: size.height }, isMobile: size.mobile, hasTouch: size.mobile });

    test("the hero demo button opens the demo on the first click once it is visible", async ({ page }, testInfo) => {
      test.skip(testInfo.project.name !== "desktop", "sizes are set per test");
      // Records, at the press itself (capture phase, before the page's own pointerdown handler skips the intro),
      // whether the intro timeline had already ended: the click must land inside the intro.
      await page.addInitScript(() => {
        window.addEventListener(
          "pointerdown",
          () => {
            (window as unknown as { __introEndedAtPress?: boolean }).__introEndedAtPress = performance.getEntriesByName("tessa:intro-end").length > 0;
          },
          { capture: true, once: true },
        );
      });
      await page.goto("/");
      const button = page.locator("[data-hero-copy]").getByRole("button", { name: "Try the demo, no sign-up" });
      await expect(button).toBeAttached();
      // The bug only shows while the particle intro plays, so the intro must really play (WebGL2, engine mode): a
      // page that fell back to the static wordmark fails here instead of passing without testing anything.
      const mode = await page.waitForFunction(() => {
        const root = document.querySelector<HTMLElement>("[data-mode]");
        if (!root || root.dataset.mode === "boot" || root.dataset.mode === "hold") return false;
        if (root.dataset.mode !== "engine") return root.dataset.mode;
        const ui = parseFloat(getComputedStyle(root).getPropertyValue("--ui"));
        return Number.isFinite(ui) && ui >= 0.6 ? "engine" : false;
      });
      expect(await mode.jsonValue(), "the particle intro must play for this test").toBe("engine");
      expect(await page.evaluate(() => performance.getEntriesByName("tessa:intro-start").length)).toBeGreaterThan(0);
      const box = await button.boundingBox();
      expect(box).not.toBeNull();
      // What sits under the button's centre and edges must be the button itself (no overlay, not inert).
      const blocked = await page.evaluate(() => {
        // Still inside the intro (its timeline has not ended): this is the moment the button used to ignore clicks.
        if (performance.getEntriesByName("tessa:intro-end").length) return ["intro already ended"];
        const b = document.querySelector("[data-hero-copy] button");
        if (!b) return ["no button"];
        const r = b.getBoundingClientRect();
        const points: [string, number, number][] = [
          ["centre", r.left + r.width / 2, r.top + r.height / 2],
          ["top", r.left + r.width / 2, r.top + 3],
          ["bottom", r.left + r.width / 2, r.bottom - 3],
          ["left", r.left + 6, r.top + r.height / 2],
          ["right", r.right - 6, r.top + r.height / 2],
        ];
        return points.filter(([, x, y]) => !b.contains(document.elementFromPoint(x, y))).map(([name]) => name);
      });
      expect(blocked, "points of the button covered or not clickable").toEqual([]);
      // A real pointer click at the centre, not a synthetic element click.
      await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2);
      expect(await page.evaluate(() => (window as unknown as { __introEndedAtPress?: boolean }).__introEndedAtPress), "pressed while the intro still ran").toBe(false);
      await page.waitForURL(/\/dashboard$/);
      await expect(page.getByRole("region", { name: "Read-only demo" })).toBeVisible();
    });
  });
}
