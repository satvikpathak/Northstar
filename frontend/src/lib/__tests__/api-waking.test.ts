import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, WAKE_GIVE_UP_MS, request, wakeDelayMs } from "../api";
import { isWaking, resetWaking } from "../waking";

const waking = (retryAfter = "5") =>
  new Response(JSON.stringify({ detail: "The server is waking up. Try again in a moment.", code: "waking_up" }), {
    status: 503,
    headers: { "content-type": "application/json", "retry-after": retryAfter },
  });
const ok = () => new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "content-type": "application/json" } });

describe("wakeDelayMs", () => {
  it("follows Retry-After in seconds, capped at 10 s", () => {
    expect(wakeDelayMs("3")).toBe(3_000);
    expect(wakeDelayMs("60")).toBe(10_000);
  });
  it("falls back to 5 s for a missing or invalid header", () => {
    expect(wakeDelayMs(null)).toBe(5_000);
    expect(wakeDelayMs("soon")).toBe(5_000);
    expect(wakeDelayMs("0")).toBe(5_000);
  });
});

describe("requests while the API wakes up", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.useFakeTimers();
    resetWaking();
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("retries a GET after Retry-After and shows the banner meanwhile", async () => {
    fetchMock.mockResolvedValueOnce(waking("2")).mockResolvedValueOnce(waking("2")).mockResolvedValueOnce(ok());
    const pending = request<{ ok: boolean }>("GET", "/projects");
    await vi.advanceTimersByTimeAsync(1);
    expect(isWaking()).toBe(true);
    await vi.advanceTimersByTimeAsync(4_000);
    await expect(pending).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(isWaking()).toBe(false);
  });

  it("never retries a write: a POST fails at once with the friendly message", async () => {
    fetchMock.mockResolvedValue(waking());
    const err = await request("POST", "/projects", { body: { title: "x" } }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(503);
    expect((err as ApiError).message).toMatch(/waking up/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(isWaking()).toBe(false);
  });

  it("gives up on a GET after about 90 s", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(waking("10")));
    const result = request("GET", "/projects").catch((e) => e);
    await vi.advanceTimersByTimeAsync(WAKE_GIVE_UP_MS + 20_000);
    const err = await result;
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(503);
    expect(fetchMock.mock.calls.length).toBeLessThanOrEqual(10);
    expect(isWaking()).toBe(false);
  });

  it("does not treat an ordinary 503 (no waking_up code) as waking", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ status: "unavailable", db: false }), {
        status: 503,
        headers: { "content-type": "application/json" },
      }),
    );
    const err = await request("GET", "/ready").catch((e) => e);
    expect((err as ApiError).status).toBe(503);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("shows the banner while a request hangs, and hides it when the answer comes", async () => {
    let answer: (r: Response) => void = () => {};
    fetchMock.mockReturnValue(new Promise<Response>((resolve) => (answer = resolve)));
    const pending = request("GET", "/projects");
    await vi.advanceTimersByTimeAsync(3_000);
    expect(isWaking()).toBe(true);
    answer(ok());
    await pending;
    expect(isWaking()).toBe(false);
  });

  it("stops waiting when the caller aborts", async () => {
    fetchMock.mockResolvedValue(waking("10"));
    const ctrl = new AbortController();
    const result = request("GET", "/projects", { signal: ctrl.signal }).catch((e) => e);
    await vi.advanceTimersByTimeAsync(1);
    ctrl.abort();
    const err = await result;
    expect((err as Error).name).toBe("AbortError");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(isWaking()).toBe(false);
  });
});
