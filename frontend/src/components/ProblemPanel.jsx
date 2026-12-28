import { Check, Coins, ListChecks, Scale, X } from "lucide-react";
import { markDistribution, sampleProblem } from "../mockData";

// Shared by Teacher and Student: problem, test-case descriptions,
// fixed mark distribution, correctness basis and token usage.
export function TestCaseList({ student }) {
  const results = Object.fromEntries((student?.testResults || []).map((t) => [t.id, t.passed]));
  return (
    <section className="card">
      <div className="card-title">
        <h2><ListChecks size={17} /> {sampleProblem.id} · {sampleProblem.title}</h2>
        <span className="badge">{sampleProblem.testCases.length} test cases</span>
      </div>
      <p className="muted">{sampleProblem.description}</p>
      <ul className="test-case-list">
        {sampleProblem.testCases.map((t) => {
          const passed = results[t.id];
          return (
            <li key={t.id} className="test-case">
              <span className={`test-chip ${passed === undefined ? "" : passed ? "pass" : "fail"}`}>
                {passed === undefined ? "•" : passed ? <Check size={12} /> : <X size={12} />} {t.id}
                {t.hidden ? " · hidden" : ""}
              </span>
              <span className="test-case-desc">
                <strong>{t.description}</strong>
                <small>Input: <code>{t.input}</code> · Expected: <code>{t.expected}</code></small>
              </span>
            </li>
          );
        })}
      </ul>
      <div className="chips">
        <span className="chip">Required function: {sampleProblem.requiredFunctions.join(", ")}</span>
        <span className="chip good">Whitelist: {sampleProblem.whitelistTerms.join(", ")}</span>
        <span className="chip bad">Banned: {sampleProblem.bannedTerms.join(", ")}</span>
      </div>
    </section>
  );
}

export function MarkDistribution() {
  return (
    <section className="card">
      <div className="card-title">
        <h2><Scale size={17} /> Mark distribution</h2>
        <span className="badge">Total 10</span>
      </div>
      <ul className="criteria">
        {markDistribution.map((m) => (
          <li key={m.key} className="criterion">
            <div className="criterion-head">
              <span className="criterion-title">{m.label}</span>
              <strong>{m.max}<small>/10</small></strong>
            </div>
            <div className="bar"><span className="full" style={{ width: `${m.max * 10}%` }} /></div>
            <p className="muted">{m.basis}</p>
          </li>
        ))}
      </ul>
      <p className="muted small">Correctness carries the most weight: marks scale with test cases passed, then syntax, required functions and whitelist terms.</p>
    </section>
  );
}

export function CorrectnessBreakdown({ student }) {
  if (!student) return null;
  const c = student.correctness;
  const rows = [
    ["Test-case correctness", `${c.testsPassed}/${c.testsTotal} passed`, c.testsPassed === c.testsTotal],
    ["Correct syntax", c.syntaxOk ? "Parses and runs" : "Syntax error", c.syntaxOk],
    ["Required functions", `${c.functionsUsed}/${c.functionsRequired} used`, c.functionsUsed === c.functionsRequired],
    ["Whitelist terms", c.whitelistOk ? "Whitelist used, no banned term" : "Banned term found", c.whitelistOk],
  ];
  return (
    <div className="correctness-list">
      {rows.map(([label, value, ok]) => (
        <div key={label} className="correctness-row">
          <span className={ok ? "ok" : "bad-ic"}>{ok ? <Check size={14} /> : <X size={14} />}</span>
          <span>{label}</span>
          <strong>{value}</strong>
        </div>
      ))}
    </div>
  );
}

export function TokenUsage({ tokens, label = "Tokens used for grading" }) {
  if (!tokens) return null;
  const total = tokens.input + tokens.output;
  return (
    <div className="token-usage">
      <span className="label"><Coins size={13} /> {label}</span>
      <strong>{total.toLocaleString()} tokens</strong>
      <small>{tokens.input.toLocaleString()} input · {tokens.output.toLocaleString()} output</small>
      <small className="muted">Visible so paid-LLM cost per submission can be estimated before switching providers.</small>
    </div>
  );
}

// Rubric breakdown: one row per rubric criterion, marks earned against its max.
// Replaces showing correctness and mark distribution as two separate blocks.
export function RubricBreakdown({ student, criteria: criteriaProp }) {
  if (!student && !criteriaProp) return null;
  const criteria = criteriaProp || student.rubricBreakdown || student.grade?.criterion_evaluations || [];
  if (criteria.length) {
    return (
      <ul className="criteria eval-list">
        {criteria.map((c) => {
          const max = Number(c.max_marks) || 0;
          const earned = Math.min(Number(c.marks_awarded) || 0, max);
          const ok = max > 0 && earned >= max;
          return (
            <li key={c.criterion_id || c.description} className="criterion">
              <div className="criterion-head">
                <span className="criterion-title">
                  <span className={ok ? "ok" : "bad-ic"}>{ok ? <Check size={14} /> : <X size={14} />}</span>
                  {" "}{c.description}
                  {c.justification && <small className="muted"> · {c.justification}</small>}
                </span>
                <strong>{earned.toFixed(1)}<small>/{max}</small></strong>
              </div>
              <div className="bar"><span className="full" style={{ width: `${max ? (earned / max) * 100 : 0}%` }} /></div>
              {c.errors?.length > 0 && (
                <ul className="criterion-errors">{c.errors.map((e) => <li key={e}>{e}</li>)}</ul>
              )}
            </li>
          );
        })}
      </ul>
    );
  }
  const c = student.correctness || {};
  const ratio = (a, b) => (b > 0 ? Math.min(a / b, 1) : 0);
  const rows = [
    { label: "Correctness", detail: c.testsTotal ? `${c.testsPassed}/${c.testsTotal} test cases passed` : "No test cases matched — needs teacher review", earned: 6 * ratio(c.testsPassed, c.testsTotal), max: 6, ok: c.testsTotal > 0 && c.testsPassed === c.testsTotal },
    { label: "Syntax", detail: c.syntaxOk ? "Parses and runs" : "Syntax error", earned: c.syntaxOk ? 1.5 : 0, max: 1.5, ok: !!c.syntaxOk },
    { label: "Required functions", detail: `${c.functionsUsed || 0}/${c.functionsRequired || 0} used`, earned: 1.5 * ratio(c.functionsUsed, c.functionsRequired), max: 1.5, ok: c.functionsRequired > 0 && c.functionsUsed >= c.functionsRequired },
    { label: "Whitelist terms", detail: c.whitelistOk ? "Used, no banned term" : "Banned term found", earned: c.whitelistOk ? 1 : 0, max: 1, ok: !!c.whitelistOk },
  ];
  return (
    <ul className="criteria eval-list">
      {rows.map((r) => (
        <li key={r.label} className="criterion">
          <div className="criterion-head">
            <span className="criterion-title">
              <span className={r.ok ? "ok" : "bad-ic"}>{r.ok ? <Check size={14} /> : <X size={14} />}</span>
              {" "}{r.label} <small className="muted">· {r.detail}</small>
            </span>
            <strong>{r.earned.toFixed(1)}<small>/{r.max}</small></strong>
          </div>
          <div className="bar"><span className="full" style={{ width: `${r.max ? (r.earned / r.max) * 100 : 0}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

export const EvaluationBreakdown = RubricBreakdown;
