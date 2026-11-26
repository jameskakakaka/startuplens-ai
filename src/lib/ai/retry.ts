import OpenAI from "openai";

export type RetryOptions = {
  maxRetries: number;
  baseDelayMs: number;
  isRetryable: (error: unknown) => boolean;
  onRetry?: (attempt: number, delayMs: number, error: unknown) => void;
  sleep?: (ms: number) => Promise<void>;
  random?: () => number;
};

const defaultSleep = (ms: number) =>
  new Promise<void>((resolve) => setTimeout(resolve, ms));

/**
 * Exponential backoff with "full jitter":
 * delay = random(0, base * 2^attempt).
 * Jitter spreads retries out so many clients do not
 * hit the provider again at the same instant.
 */
export function backoffDelayMs(
  attempt: number,
  baseDelayMs: number,
  random: () => number = Math.random,
): number {
  return Math.round(random() * baseDelayMs * 2 ** attempt);
}

export async function withRetry<T>(
  fn: () => Promise<T>,
  options: RetryOptions,
): Promise<T> {
  const sleep = options.sleep ?? defaultSleep;
  const random = options.random ?? Math.random;

  for (let attempt = 0; ; attempt++) {
    try {
      return await fn();
    } catch (error) {
      const canRetry =
        attempt < options.maxRetries && options.isRetryable(error);

      if (!canRetry) throw error;

      const delayMs = backoffDelayMs(attempt, options.baseDelayMs, random);
      options.onRetry?.(attempt + 1, delayMs, error);
      await sleep(delayMs);
    }
  }
}

const NON_RETRYABLE_CODES = new Set([
  "insufficient_quota",
  "credit_balance_exhausted",
]);

/**
 * Retry only transient failures:
 * - network errors / timeouts (APIError without an HTTP status)
 * - 429 rate limits (but NOT exhausted quota: retrying cannot fix that)
 * - 5xx provider errors
 * Never retry 4xx client errors (bad request, auth): they fail the same way.
 */
export function isRetryableOpenAIError(error: unknown): boolean {
  if (!(error instanceof OpenAI.APIError)) return false;

  if (error.code && NON_RETRYABLE_CODES.has(error.code)) return false;

  const status = error.status;
  if (status === undefined) return true;
  return status === 429 || status >= 500;
}
