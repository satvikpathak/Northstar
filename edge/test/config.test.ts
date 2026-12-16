import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { KEEP_WARM_CRON, WEEKLY_CHECKIN_CRON } from "../src/proxy";

const toml: string = readFileSync(`${__dirname}/../wrangler.toml`, "utf8");

it("wrangler.toml schedules exactly the crons the handler knows", () => {
  const line = toml.split("\n").find((l) => l.startsWith("crons"));
  expect(line).toBe(`crons = ["${KEEP_WARM_CRON}", "${WEEKLY_CHECKIN_CRON}"]`);
});

it("the weekly check-in ships switched off and the web app is a service binding", () => {
  expect(toml).toMatch(/^WEEKLY_CHECKIN = "off"$/m);
  expect(toml).toMatch(/\[\[services\]\]\nbinding = "WEB"\nservice = "northstar-web"/);
  expect(toml).not.toMatch(/^WEB_ORIGIN/m);
});
