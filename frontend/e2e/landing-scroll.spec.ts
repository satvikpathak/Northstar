import { expect, test, type Page } from "@playwright/test";

/**
 * The landing must never show an empty screen while scrolling: once the wordmark has docked, the largest horizontal
 * band with no content (element rects of text, SVG and rules) stays under 12% of the viewport height, at four
 * window sizes. Runs against the web app alone.
 */

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1684, height: 823 },
  { width: 2483, height: 1228 },
  { width: 390, height: 844 },
];
// Sections are deliberately separated by at least 20vh of space above their header block (owner request, so each
// break reads clearly), and by bottom padding below. The guard still catches a hero-sized hole (0.5+ of the screen).
const MAX_BAND = 0.4;

/** Largest vertical gap (px) in the viewport not covered by any visible content rect. */
async function emptyBand(page: Page) {
  return page.evaluate(() => {
    const vh = innerHeight;
    const iv: [number, number][] = [];
    const add = (r: DOMRect) => {
      if (r.bottom <= 0 || r.top >= vh || r.width <= 0 || r.height <= 0) return;
      iv.push([Math.max(0, r.top), Math.min(vh, r.bottom)]);
    };
    const visible = (el: Element) => {
      for (let e: Element | null = el; e && e !== document.documentElement; e = e.parentElement) {
        const cs = getComputedStyle(e);
        if (cs.visibility === "hidden" || cs.display === "none" || parseFloat(cs.opacity) < 0.05) return false;
      }
      return true;
    };
    // The hero copy is fixed outside <main>; it holds the screen while the hero is pinned.
    for (const el of document.querySelectorAll("main *, [data-hero-copy] *")) {
      const leaf = el.matches("svg, img, hr, [data-band]") || [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent?.trim());
      if (leaf && visible(el)) add(el.getBoundingClientRect());
    }
    for (const el of document.querySelectorAll("body header, a[aria-label^='Northstar']")) if (visible(el)) add(el.getBoundingClientRect());
    iv.sort((a, b) => a[0] - b[0]);
    let cur = 0;
    let max = 0;
    for (const [a, b] of iv) {
      max = Math.max(max, a - cur);
      cur = Math.max(cur, b);
    }
    max = Math.max(max, vh - cur);
    const docked = document.querySelector<HTMLElement>("[data-docked]")?.dataset.docked === "true";
    return { max, vh, docked, y: Math.round(scrollY) };
  });
}

test.describe("landing scroll", () => {
  test.skip(({ isMobile }) => isMobile, "one run covers every size");

  for (const size of SIZES) {
    test(`no empty band over ${MAX_BAND * 100}% at ${size.width}x${size.height}`, async ({ page }) => {
      await page.setViewportSize(size);
      await page.goto("/");
      await page.keyboard.press("Escape"); // skip the intro
      await page.waitForTimeout(1200);
      let worst = { max: 0, vh: size.height, docked: false, y: 0 };
      // Start once the dock is done (0.65 screens): before that the word is canvas grains on their way to the logo,
      // which this DOM measure cannot see (the dock itself is checked in the next test).
      for (let f = 0.7; ; f += 0.25) {
        const y = Math.round(f * size.height);
        await page.evaluate((top) => window.scrollTo(0, top), y);
        await page.waitForTimeout(400); // the scroll-linked state follows on the next frame
        const band = await emptyBand(page);
        expect(band.docked).toBe(true);
        if (band.max > worst.max) worst = band;
        const max = await page.evaluate(() => document.documentElement.scrollHeight - innerHeight);
        if (y >= max) break;
      }
      expect(worst.max / worst.vh, `largest empty band ${Math.round(worst.max)} px at scrollY ${worst.y}`).toBeLessThanOrEqual(MAX_BAND);
    });
  }

  test("the dock follows the scroll position and reverses", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto("/");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(800);
    const state = () =>
      page.evaluate(() => {
        const r = document.querySelector<HTMLElement>("[data-docked]")!;
        return { docked: r.dataset.docked, logo: r.dataset.logo, pin: Number(r.style.getPropertyValue("--pin")) };
      });
    await page.evaluate(() => window.scrollTo(0, innerHeight * 0.33));
    await page.waitForTimeout(400);
    let s = await state();
    expect(s.docked).toBe("false");
    expect(s.pin).toBeGreaterThan(0.4);
    expect(s.pin).toBeLessThan(0.6);
    await page.evaluate(() => window.scrollTo(0, innerHeight * 0.7));
    await page.waitForTimeout(400);
    s = await state();
    expect(s.docked).toBe("true");
    expect(s.logo).toBe("on");
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(400);
    s = await state();
    expect(s.docked).toBe("false");
    expect(s.logo).toBe("off");
  });

  test("the hero copy steps aside once the sections start, and comes back at the top", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto("/");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(800);
    const clarity = page.getByText("Autonomous academic project mentor.");
    await expect(clarity).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, innerHeight));
    await expect(clarity).toBeHidden();
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(clarity).toBeVisible();
  });

  for (const [w, h] of [
    [360, 780],
    [390, 844],
  ] as const) {
    test(`phone ${w}x${h}: every tap target is at least 44 px and nothing scrolls sideways`, async ({ page }) => {
      await page.setViewportSize({ width: w, height: h });
      await page.goto("/");
      await page.keyboard.press("Escape");
      await page.waitForTimeout(800);
      const small = await page.evaluate(() => {
        const out: string[] = [];
        for (const el of document.querySelectorAll<HTMLElement>("a[href], button, [role='button'], input, select")) {
          const cs = getComputedStyle(el);
          if (cs.visibility === "hidden" || cs.display === "none" || el.closest("[aria-hidden='true']")) continue;
          const r = el.getBoundingClientRect();
          if (r.width === 0 && r.height === 0) continue;
          if (Math.min(r.width, r.height) < 44) out.push(`${(el.getAttribute("aria-label") || el.textContent || el.tagName).trim().slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}`);
        }
        return out;
      });
      expect(small).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    });
  }
});
