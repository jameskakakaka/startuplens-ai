
import "server-only";

import OpenAI from "openai";

import { OPENAI_TIMEOUT_MS } from "./config";

let client: OpenAI | null = null;

export function getOpenAIClient(): OpenAI {
  const apiKey = process.env.OPENAI_API_KEY;

  if (!apiKey) {
    throw new Error(
      "OPENAI_API_KEY is not configured.",
    );
  }

  if (!client) {
    client = new OpenAI({
      apiKey,

      timeout: OPENAI_TIMEOUT_MS,

      // SDK retries are off: retries are done explicitly in
      // analyze-startup.ts so each one is bounded and logged.
      maxRetries: 0,
    });
  }

  return client;
}

