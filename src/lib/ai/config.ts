// Single source of truth for AI runtime configuration.
// Both the route (for logging) and the service (for the API call)
// read the model from here, so they can never disagree.

export const DEFAULT_OPENAI_MODEL = "gpt-5.4-mini";

export function getOpenAIModel(): string {
  const configured = process.env.OPENAI_MODEL?.trim();
  return configured ? configured : DEFAULT_OPENAI_MODEL;
}

// Retries are bounded because every retry is a billable request.
export const OPENAI_MAX_RETRIES = 2;
export const OPENAI_RETRY_BASE_DELAY_MS = 500;
export const OPENAI_TIMEOUT_MS = 30_000;
