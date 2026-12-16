import { describe, expect, it } from "vitest";
import { resolveApiUrl } from "../config";

describe("resolveApiUrl", () => {
  it("is same-origin in a production build without NEXT_PUBLIC_API_URL", () => {
    expect(resolveApiUrl(undefined, "production")).toBe("");
    expect(resolveApiUrl("", "production")).toBe("");
    expect(resolveApiUrl("   ", "production")).toBe("");
  });
  it("defaults to the local API under next dev", () => {
    expect(resolveApiUrl(undefined, "development")).toBe("http://localhost:8000");
  });
  it("uses an explicit value without trailing slashes", () => {
    expect(resolveApiUrl("http://localhost:18001/", "production")).toBe("http://localhost:18001");
  });
});
