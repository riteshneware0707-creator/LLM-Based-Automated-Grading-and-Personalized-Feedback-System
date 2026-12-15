import { PIPELINE_STAGES } from "../contracts";

// Compact progress bar instead of an 8-column stepper that gets cramped.
export default function PipelineProgress({ activeStage }) {
  const total = PIPELINE_STAGES.length;
  const stage = PIPELINE_STAGES[Math.min(activeStage, total - 1)];
  const pct = Math.round(((activeStage + 1) / total) * 100);
  return (
    <div className="card progress-card" role="status" aria-live="polite">
      <div className="progress-head">
        <strong>{stage.label}</strong>
        <span>Step {Math.min(activeStage + 1, total)} of {total}</span>
      </div>
      <div className="progress-track"><span style={{ width: `${pct}%` }} /></div>
      <p>{stage.detail}</p>
    </div>
  );
}
