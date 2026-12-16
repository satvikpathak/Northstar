import { describe, expect, it } from "vitest";
import { isInternalNavigation } from "../route-progress";

const base = { button: 0, modified: false, target: null, download: false, current: "https://pp.example.com/dashboard" };

describe("isInternalNavigation", () => {
  it("is true for a plain click on a link to another page of the app", () => {
    expect(isInternalNavigation({ ...base, href: "/projects/1" })).toBe(true);
    expect(isInternalNavigation({ ...base, href: "/dashboard?tab=2" })).toBe(true);
  });
  it("ignores the same page and hash-only links", () => {
    expect(isInternalNavigation({ ...base, href: "/dashboard" })).toBe(false);
    expect(isInternalNavigation({ ...base, href: "#top" })).toBe(false);
  });
  it("ignores new tabs, modified clicks, other buttons, downloads and external links", () => {
    expect(isInternalNavigation({ ...base, href: "/projects/1", target: "_blank" })).toBe(false);
    expect(isInternalNavigation({ ...base, href: "/projects/1", modified: true })).toBe(false);
    expect(isInternalNavigation({ ...base, href: "/projects/1", button: 1 })).toBe(false);
    expect(isInternalNavigation({ ...base, href: "/plan.ics", download: true })).toBe(false);
    expect(isInternalNavigation({ ...base, href: "https://github.com/x/y" })).toBe(false);
    expect(isInternalNavigation({ ...base, href: "//evil.example/x" })).toBe(false);
    expect(isInternalNavigation({ ...base, href: null })).toBe(false);
  });
});
