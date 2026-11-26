import { describe, expect, it } from "vitest";

import {
  signAnalysis,
  verifyAnalysisSignature,
} from "@/lib/analysis-signature";

import { fixtureAnalysis, fixtureInput } from "../fixtures/analysis";

const payload = {
  input: fixtureInput,
  analysis: fixtureAnalysis,
  model: "gpt-5.4-mini",
};

describe("analysis signature", () => {
  it("verifies an untouched payload", () => {
    const sig = signAnalysis(payload, "s1");
    expect(verifyAnalysisSignature(payload, sig, "s1")).toBe(true);
  });

  it("rejects a tampered payload", () => {
    const sig = signAnalysis(payload, "s1");
    const tampered = { ...payload, model: "other-model" };
    expect(verifyAnalysisSignature(tampered, sig, "s1")).toBe(false);
  });

  it("rejects a signature made with another secret", () => {
    const sig = signAnalysis(payload, "attacker");
    expect(verifyAnalysisSignature(payload, sig, "s1")).toBe(false);
  });

  it("rejects a malformed signature without throwing", () => {
    expect(verifyAnalysisSignature(payload, "abc", "s1")).toBe(false);
  });
});
