import { useState } from "react";
import { AlertTriangle, Check, Copy, ScanSearch, ShieldCheck, Target } from "lucide-react";
import CodeViewer from "./CodeViewer";

function AnalysisChips({ analysis }) {
  if (!analysis) return null;
  return (
    <div className="chips">
      {analysis.syntax_ok ? (
        <span className="chip good"><ShieldCheck size={13} /> Syntax OK</span>
      ) : (
        <span className="chip bad"><AlertTriangle size={13} /> Syntax error, line {analysis.syntax_error?.line}</span>
      )}
      {analysis.structural_similarity != null && (
        <span className="chip"><ScanSearch size={13} /> {Math.round(analysis.structural_similarity * 100)}% similar to reference</span>
      )}
      {analysis.has_loop && <span className="chip">Loop</span>}
      {analysis.has_recursion && <span className="chip">Recursion</span>}
      {!analysis.has_conditional && analysis.syntax_ok && <span className="chip warn">No edge-case guard</span>}
      {(analysis.unused_variables || []).map((n) => <span className="chip warn" key={n}>Unused: {n}</span>)}
    </div>
  );
}

function Criterion({ c }) {
  const pct = c.max_marks ? (c.marks_awarded / c.max_marks) * 100 : 0;
  const full = c.marks_awarded >= c.max_marks;
  return (
    <li className="criterion">
      <div className="criterion-head">
        <span className="criterion-title">
          {full ? <Check size={14} className="ok" /> : <AlertTriangle size={14} className="warn-ic" />}
          {c.description}
        </span>
        <strong>{c.marks_awarded}<small>/{c.max_marks}</small></strong>
      </div>
      <div className="bar"><span className={full ? "full" : ""} style={{ width: `${pct}%` }} /></div>
      {c.errors.length ? (
        <ul className="criterion-errors">{c.errors.map((e) => <li key={e}>{e}</li>)}</ul>
      ) : (
        <p className="muted">{c.justification}</p>
      )}
    </li>
  );
}

export default function QuestionCard({ block, grade, analysis, theme }) {
  const [copied, setCopied] = useState(false);

  async function copyFeedback() {
    try {
      await navigator.clipboard.writeText(grade.student_feedback);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard unavailable */ }
  }

  return (
    <article className="card question-card">
      <header className="question-head">
        <div>
          {block.question_title && (
            <h3>{block.question_id?.toUpperCase()} · {block.question_title}</h3>
          )}
          {block.question_text && <p className="muted">{block.question_text}</p>}
        </div>
        {grade && <span className="score-pill">{grade.total_score}<small>/{grade.max_score}</small></span>}
      </header>

      <CodeViewer code={block.code} language={block.language} theme={theme} />
      <AnalysisChips analysis={analysis} />

      {grade && (
        <>
          <h4 className="section-title">Rubric breakdown</h4>
          <ul className="criteria">
            {grade.criterion_evaluations.map((c) => <Criterion key={c.criterion_id} c={c} />)}
          </ul>

          <div className="feedback">
            <div className="feedback-head">
              <h4 className="section-title">Feedback</h4>
              <button type="button" className="copy-btn" onClick={copyFeedback} aria-live="polite">
                {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <p>{grade.student_feedback}</p>
          </div>

          {grade.weak_topics?.length > 0 && (
            <div className="practice">
              <h4 className="section-title"><Target size={14} /> Practice next</h4>
              <div className="practice-grid">
                {grade.weak_topics.map((t) => (
                  <div className="practice-item" key={t.topic}>
                    <strong>{t.topic}</strong>
                    <p>{t.suggestion}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </article>
  );
}
