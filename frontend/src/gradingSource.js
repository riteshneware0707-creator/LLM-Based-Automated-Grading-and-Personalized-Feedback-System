const providerNames = {
  gemini: "Gemini",
  ollama: "Ollama",
  openai: "OpenAI",
  anthropic: "Anthropic",
};

export function gradingSourceLabel(grade) {
  const provider = grade?.evaluator_provider;
  const model = grade?.evaluator_model;

  if (provider === "evidence" || grade?.evaluator?.startsWith("evidence")) {
    return grade.evaluator?.includes("fallback")
      ? "Evidence-based fallback"
      : "Evidence-based grading";
  }
  if (provider === "mixed" || model === "mixed") return "Mixed grading methods";
  if (provider && model) {
    return `${providerNames[provider] || provider} (${model})`;
  }
  return "Automated grading";
}

export function gradingStatusLabel(status) {
  return status === "LLM graded" ? "Auto graded" : status;
}
