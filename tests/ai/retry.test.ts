import OpenAI from "openai";
import { describe, expect, it, vi } from "vitest";

import {
  backoffDelayMs,
  isRetryableOpenAIError,
  withRetry,
} from "@/lib/ai/retry";

function apiError(status: number | undefined, code?: string) {
  return new OpenAI.APIError(
    status,
    code ? { code } : undefined,
    "mock",
    new Headers(),
  );
}

const noSleep = () => Promise.resolve();

describe("backoffDelayMs", () => {
  it("doubles the upper bound each attempt", () => {
    const max = () => 1; // random() at its maximum
    expect(backoffDelayMs(0, 500, max)).toBe(500);
    expect(backoffDelayMs(1, 500, max)).toBe(1000);
    expect(backoffDelayMs(2, 500, max)).toBe(2000);
  });
});

describe("isRetryableOpenAIError", () => {
  it.each([
    [429, undefined, true],
    [500, undefined, true],
    [503, undefined, true],
    [undefined, undefined, true], // network error / timeout
    [400, undefined, false],
    [401, undefined, false],
    [429, "insufficient_quota", false],
  ])("status %s code %s -> %s", (status, code, expected) => {
    expect(isRetryableOpenAIError(apiError(status, code))).toBe(expected);
  });

  it("does not retry non-API errors", () => {
    expect(isRetryableOpenAIError(new Error("bug"))).toBe(false);
  });
});

describe("withRetry", () => {
  it("returns after a transient failure", async () => {
    const fn = vi
      .fn()
      .mockRejectedValueOnce(apiError(503))
      .mockResolvedValue("ok");
    const onRetry = vi.fn();

    await expect(
      withRetry(fn, {
        maxRetries: 2,
        baseDelayMs: 10,
        isRetryable: isRetryableOpenAIError,
        onRetry,
        sleep: noSleep,
      }),
    ).resolves.toBe("ok");

    expect(fn).toHaveBeenCalledTimes(2);
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("stops after maxRetries", async () => {
    const fn = vi.fn().mockRejectedValue(apiError(429));

    await expect(
      withRetry(fn, {
        maxRetries: 2,
        baseDelayMs: 10,
        isRetryable: isRetryableOpenAIError,
        sleep: noSleep,
      }),
    ).rejects.toBeInstanceOf(OpenAI.APIError);

    expect(fn).toHaveBeenCalledTimes(3); // 1 try + 2 retries
  });

  it("never retries a non-retryable error", async () => {
    const fn = vi.fn().mockRejectedValue(apiError(401));

    await expect(
      withRetry(fn, {
        maxRetries: 2,
        baseDelayMs: 10,
        isRetryable: isRetryableOpenAIError,
        sleep: noSleep,
      }),
    ).rejects.toBeInstanceOf(OpenAI.APIError);

    expect(fn).toHaveBeenCalledTimes(1);
  });
});
