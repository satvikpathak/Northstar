import { expect, it } from "vitest";
import * as entry from "../src/index";

// workerd refuses to start a Worker whose main module exports anything other than handlers (found with wrangler dev:
// "Incorrect type for map entry 'API_CSP'"), so the entry module may export the default handler only.
it("the Worker entry module exports only the default handler", () => {
  expect(Object.keys(entry)).toEqual(["default"]);
  expect(typeof entry.default.fetch).toBe("function");
});
