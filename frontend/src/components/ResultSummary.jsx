import { AlertTriangle, BarChart3, Check, X } from "lucide-react";
import { gradingSourceLabel } from "../gradingSource";

function ScoreRing({ percent, total, max }) {
  const r = 59, c = 2 * Math.PI * r;
  return (
    <div className="score-ring" role="img" aria-label={`Score ${total} of ${max}, ${percent} percent`}>
      <svg width="144" height="144" viewBox="0 0 144 144">
        <circle className="ring-track" cx="72" cy="72" r={r} />
        <circle className={`ring-value ${percent >= 70 ? "good" : percent >= 40 ? "mid" : "low"}`}
          cx="72" cy="72" r={r} strokeDasharray={c} strokeDashoffset={c - (percent / 100) * c} />
      </svg>
      <div className="ring-center">
        <strong>{total}<small>/{max}</small></strong>
        <span>{percent}%</span>
      </div>
    </div>
  );
}

export default function ResultSummary({ grade, role }) {
  const percent = Math.round((grade.total_score / grade.max_score) * 100);
  const confidence = Math.round(grade.confidence * 100);
  const tests = grade.test_summary;
  return (
    <section className="card summary-card" aria-label="Grade summary">
      <div className="summary-top">
        <ScoreRing percent={percent} total={grade.total_score} max={grade.max_score} />
        <div className="summary-status">
          {grade.needs_faculty_review ? (
            <span className="badge badge-warn"><AlertTriangle size={12} /> Faculty review</span>
          ) : (
            <span className="badge badge-good"><Check size={12} /> Auto-finalized</span>
          )}
          <span className="muted small">Graded by {gradingSourceLabel(grade)}</span>
        </div>
      </div>

      <div className="summary-block">
        <span className="label">Grading confidence</span>
        <div className="meter-row">
          <span className="meter"><span style={{ width: `${confidence}%` }} /></span>
          <strong>{confidence}%</strong>
        </div>
      </div>

      <div className="summary-block">
        <span className="label">Tests · {tests.passed}/{tests.total} passed{tests.runner ? ` · ${tests.runner}` : ""}</span>
        <div className="test-chips">
          {(tests.results || []).map((t) => (
            <span key={t.id} className={`test-chip ${t.passed ? "pass" : "fail"}${t.hidden ? " hidden-test" : ""}`}
              title={t.error || (t.passed ? "Passed" : `Expected ${t.expected}, got ${t.actual}`)}>
              {t.passed ? <Check size={12} /> : <X size={12} />} {t.id}
            </span>
          ))}
          {!tests.total && <span className="muted small">No tests for this question</span>}
        </div>
        {tests.first_failure && <div className="alert alert-warn">First failing test: {tests.first_failure}</div>}
      </div>

      {role === "teacher" && grade.teacher_summary && (
        <div className="summary-block insight">
          <span className="label"><BarChart3 size={12} /> Class insight</span>
          <p>{grade.teacher_summary}</p>
        </div>
      )}
    </section>
  );
}
