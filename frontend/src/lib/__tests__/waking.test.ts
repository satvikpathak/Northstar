import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SLOW_MS, isWaking, markRetrying, resetWaking, subscribeWaking, trackRequest } from "../waking";

describe("waking store", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetWaking();
  });
  afterEach(() => vi.useRealTimers());

  it("stays quiet for requests that finish within the slow threshold", () => {
    const done = trackRequest();
    vi.advanceTimersByTime(SLOW_MS - 1);
    done();
    vi.advanceTimersByTime(SLOW_MS * 2);
    expect(isWaking()).toBe(false);
  });

  it("shows once a request has been pending longer than the threshold, and hides when it completes", () => {
    const seen: boolean[] = [];
    const off = subscribeWaking(() => seen.push(isWaking()));
    const done = trackRequest();
    vi.advanceTimersByTime(SLOW_MS);
    expect(isWaking()).toBe(true);
    done();
    expect(isWaking()).toBe(false);
    expect(seen).toEqual([true, false]);
    off();
  });

  it("stays shown until every slow request and retry wait is over", () => {
    const a = trackRequest();
    const b = trackRequest();
    vi.advanceTimersByTime(SLOW_MS);
    const stop = markRetrying();
    a();
    expect(isWaking()).toBe(true);
    b();
    expect(isWaking()).toBe(true);
    stop();
    expect(isWaking()).toBe(false);
  });

  it("ignores a second call of the same done function", () => {
    const a = trackRequest();
    const b = trackRequest();
    vi.advanceTimersByTime(SLOW_MS);
    a();
    a();
    expect(isWaking()).toBe(true);
    b();
    expect(isWaking()).toBe(false);
  });
});
