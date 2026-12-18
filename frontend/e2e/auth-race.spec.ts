import { expect, test } from "@playwright/test";

/**
 * A slow first /auth/me (the API waking up) must not undo "Try the demo": its answer belongs to the token the page
 * started with, so a late 401 must not sign the demo out, and a late 200 must not bring the old account back.
 * Needs a stack with PUBLIC_DEMO on; E2E_BASE_URL may be the live site.
 */

test.skip(({ isMobile }) => isMobile, "one viewport is enough");

for (const late of [401, 200] as const) {
  test(`a late ${late} from the first /auth/me does not undo the demo`, async ({
    page,
  }) => {
    await page.addInitScript(() => {
      if (!sessionStorage.getItem("seeded")) {
        localStorage.setItem("pp_token", "stale-token-from-an-old-visit");
        sessionStorage.setItem("seeded", "1");
      }
    });
    let intercepted = false;
    let release!: () => void;
    const held = new Promise<void>((r) => (release = r));
    await page.route("**/api/auth/me", async (route) => {
      const auth = route.request().headers()["authorization"] ?? "";
      if (!auth.includes("stale-token-from-an-old-visit"))
        return route.continue();
      intercepted = true;
      await held; // answered only after the demo has started
      if (late === 401)
        return route.fulfill({
          status: 401,
          contentType: "application/json",
          body: '{"detail":"Not authenticated"}',
        });
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: 999,
          email: "old@example.test",
          name: "Old Account",
          role: "student",
          demo: false,
        }),
      });
    });
    await page.goto("/login");
    const student = page
      .getByRole("button", { name: /Student view/ })
      .locator("visible=true")
      .first();
    await expect(student).toBeVisible();
    await student.click();
    await expect(
      page.getByRole("region", { name: "Read-only demo" }),
    ).toBeVisible();
    expect(
      intercepted,
      "the first /auth/me was sent with the old token and is still waiting",
    ).toBe(true);
    const answered = page.waitForResponse(
      (r) =>
        r.url().includes("/auth/me") &&
        (r.request().headers()["authorization"] ?? "").includes("stale-token"),
    );
    release();
    expect((await answered).status()).toBe(late);
    await page.waitForTimeout(1_500); // let the app handle the late answer
    await expect(page).not.toHaveURL(/\/login/);
    await expect(
      page.getByRole("region", { name: "Read-only demo" }),
    ).toBeVisible();
    await expect(page.getByText("Old Account")).toHaveCount(0);
  });
}

/**
 * Another tab changes the session while this tab's first /auth/me is still waiting: this tab must settle on the new
 * session (or the login page), never spin forever. A real other tab fires a `storage` event; the test covers both
 * that and a missed event (the late answer itself notices the change).
 */
const API = process.env.E2E_API_URL ?? "";

async function demoToken(
  request: import("@playwright/test").APIRequestContext,
  baseURL: string,
): Promise<string> {
  const res = await request.post(`${API || baseURL}/api/demo/session`, {
    data: { role: "student" },
  });
  expect(res.ok(), `demo session: ${res.status()}`).toBe(true);
  return (await res.json()).token as string;
}

for (const late of [401, 200] as const) {
  for (const change of ["other account", "signed out"] as const) {
    for (const event of [true, false]) {
      test(`another tab: ${change}${event ? "" : " (no storage event)"} while the first /auth/me waits, late ${late}`, async ({
        page,
        request,
        baseURL,
      }) => {
        const next =
          change === "other account"
            ? await demoToken(request, baseURL!)
            : null;
        await page.addInitScript(() => {
          if (!sessionStorage.getItem("seeded")) {
            localStorage.setItem("pp_token", "stale-token-from-an-old-visit");
            sessionStorage.setItem("seeded", "1");
          }
        });
        let intercepted = false;
        let release!: () => void;
        const held = new Promise<void>((r) => (release = r));
        await page.route("**/api/auth/me", async (route) => {
          const auth = route.request().headers()["authorization"] ?? "";
          if (!auth.includes("stale-token-from-an-old-visit"))
            return route.continue();
          intercepted = true;
          await held;
          if (late === 401)
            return route.fulfill({
              status: 401,
              contentType: "application/json",
              body: '{"detail":"Not authenticated"}',
            });
          return route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              id: 999,
              email: "old@example.test",
              name: "Old Account",
              role: "student",
              demo: false,
            }),
          });
        });
        await page.goto("/dashboard");
        await expect.poll(() => intercepted).toBe(true);
        await expect(page.getByLabel("Loading")).toBeVisible();
        // The other tab writes storage; the browser tells this tab with a storage event.
        await page.evaluate(
          ({ token, fire }) => {
            if (token) localStorage.setItem("pp_token", token);
            else localStorage.removeItem("pp_token");
            if (fire)
              window.dispatchEvent(
                new StorageEvent("storage", {
                  key: "pp_token",
                  newValue: token,
                  storageArea: localStorage,
                }),
              );
          },
          { token: next, fire: event },
        );
        const answered = page.waitForResponse(
          (r) =>
            r.url().includes("/auth/me") &&
            (r.request().headers()["authorization"] ?? "").includes(
              "stale-token",
            ),
        );
        release();
        expect((await answered).status()).toBe(late);
        await page.waitForTimeout(1_000); // let the app handle the late answer
        if (next) {
          await expect(
            page.getByRole("region", { name: "Read-only demo" }),
          ).toBeVisible({ timeout: 15_000 });
          await expect(page).toHaveURL(/\/dashboard/);
        } else {
          await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
        }
        await expect(page.getByText("Old Account")).toHaveCount(0);
      });
    }
  }
}
