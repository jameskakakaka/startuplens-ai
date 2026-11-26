
import "server-only";

import OpenAI from "openai";
import { zodTextFormat } from "openai/helpers/zod";

import { getOpenAIClient } from "./client";
import {
  getOpenAIModel,
  OPENAI_MAX_RETRIES,
  OPENAI_RETRY_BASE_DELAY_MS,
} from "./config";
import { isRetryableOpenAIError, withRetry } from "./retry";
import { logEvent } from "@/lib/observability";

import {
  buildStartupAnalysisPrompt,
  STARTUP_ANALYSIS_SYSTEM_INSTRUCTIONS,
} from "./startup-analysis-prompt";

import {
  StartupAnalysisModelSchema,
  type StartupAnalysis,
} from "@/schemas/analysis";

import {
  StartupInputSchema,
  type StartupInput,
} from "@/schemas/startup";

import {
  AIOutputValidationError,
  validateAIResponse,
} from "./validate-ai-response";

export class AIAnalysisError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options);
    this.name = "AIAnalysisError";
  }
}

export async function analyzeStartup(
  input: StartupInput,
  requestId: string | null = null,
): Promise<StartupAnalysis> {
  // Validate the input again at service boundary.
  const validatedInput = StartupInputSchema.parse(input);

  // Separate prompt construction from model invocation.
  const prompt = buildStartupAnalysisPrompt(
    validatedInput,
  );

  const openai = getOpenAIClient();

  try {
    const callModel = () => openai.responses.parse({
      model: getOpenAIModel(),

      input: [
        {
          role: "system",
          content:
            STARTUP_ANALYSIS_SYSTEM_INSTRUCTIONS,
        },
        {
          role: "user",
          content: prompt,
        },
      ],

      text: {
        format: zodTextFormat(
          StartupAnalysisModelSchema,
          "startup_analysis_v2",
        ),
      },

      max_output_tokens: 4500,
      store: false,
    });

    const response = await withRetry(callModel, {
      maxRetries: OPENAI_MAX_RETRIES,
      baseDelayMs: OPENAI_RETRY_BASE_DELAY_MS,
      isRetryable: isRetryableOpenAIError,
      onRetry: (attempt, delayMs, error) =>
        logEvent("info", "ai.analysis.retry", {
          requestId,
          attempt,
          delayMs,
          upstreamStatus:
            error instanceof OpenAI.APIError
              ? (error.status ?? null)
              : null,
        }),
    });

    if (response.status !== "completed") {
      throw new AIAnalysisError(
        `AI response not completed (status: ${response.status}).`,
      );
    }

    if (response.output_parsed == null) {
      throw new AIAnalysisError(
        "AI returned no structured analysis (or refused the request).",
      );
    }

    // Strict runtime product contract.
    return validateAIResponse(
      response.output_parsed,
    );
  } catch (error) {
    if (
      error instanceof OpenAI.APIError ||
      error instanceof AIAnalysisError ||
      error instanceof AIOutputValidationError
    ) {
      throw error;
    }

    // Keep the original error as `cause` for debugging,
    // but do not leak its message to the client.
    throw new AIAnalysisError(
      "Unexpected AI generation failure.",
      { cause: error },
    );
  }
}

