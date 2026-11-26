import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";

import type { StartupAnalysis } from "@/schemas/analysis";
import type { StartupInput } from "@/schemas/startup";

/**
 * Why this exists: the browser sends the analysis back to
 * POST /api/analyses to save it. Without a signature, anyone
 * could save a fabricated report that never came from the model.
 *
 * /api/analyze signs {input, analysis, model} with an HMAC
 * secret only the server knows; /api/analyses refuses to save
 * a payload whose signature does not match.
 *
 * Both sides sign the *Zod-parsed* objects, so key order and
 * trimming are identical and JSON.stringify is deterministic.
 */

export type SignedPayload = {
  input: StartupInput;
  analysis: StartupAnalysis;
  model: string | null;
};

let devSecret: string | null = null;

export function getSigningSecret(): string {
  const configured = process.env.ANALYSIS_SIGNING_SECRET?.trim();
  if (configured) return configured;

  if (process.env.NODE_ENV === "production") {
    throw new Error("ANALYSIS_SIGNING_SECRET is not configured.");
  }

  // Dev fallback: a per-process random secret. Saves work
  // within one `next dev` session; restart invalidates them.
  devSecret ??= randomBytes(32).toString("hex");
  return devSecret;
}

export function signAnalysis(payload: SignedPayload, secret: string): string {
  const canonical = JSON.stringify({
    input: payload.input,
    analysis: payload.analysis,
    model: payload.model,
  });

  return createHmac("sha256", secret).update(canonical).digest("hex");
}

export function verifyAnalysisSignature(
  payload: SignedPayload,
  signature: string,
  secret: string,
): boolean {
  const expected = Buffer.from(signAnalysis(payload, secret), "hex");
  const received = Buffer.from(signature, "hex");

  // Constant-time comparison avoids leaking how many bytes matched.
  return (
    expected.length === received.length && timingSafeEqual(expected, received)
  );
}
