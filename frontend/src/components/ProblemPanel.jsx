import { Check, Coins, ListChecks, Scale, X } from "lucide-react";
import { markDistribution } from "../mockData";

// Shared by Teacher and Student: submission-specific test details,
// mark distribution, correctness basis and token usage.
export function TestCaseList({
  student,
  testCases = student?.testCases || [],
  testResults = student?.testResults || [],
  problem = student?.problem || {},
}) {
  if (!testCases.length && !testResults.length && !problem.description) return null;
  const results = Object.fromEntries(testResults.map((test) => [test.id, test]));
  const cases = testCases.length
    ? testCases
    : testResults.map((test) => ({ id: test.id, hidden: test.hidden }));
  const bannedTerms = problem.bannedTerms || [];
  return (
    <section className="card">
      <div className="card-title">
        <h2><ListChecks size={17} /> {problem.title || "Test execution"}</h2>
        <span className="badge">{cases.length} test cases</span>
      </div>
      {problem.description && <p className="muted">{problem.description}</p>}
      <ul className="test-case-list">
        {cases.map((test, index) => {
          const result = results[test.id];
          const passed = result?.passed;
          const label = test.hidden ? `Hidden case ${index + 1}` : test.description || test.id;
          const details = [];
          if (!test.hidden && test.call) details.push(`Call: ${test.call}`);
          else if (!test.hidden && test.input != null) {
            details.push(`Input: ${typeof test.input === "string" ? test.input : JSON.stringify(test.input)}`);
          }
          if (!test.hidden && test.expected != null) {
            details.push(`Expected: ${typeof test.expected === "string" ? test.expected : JSON.stringify(test.expected)}`);
          }
          if (!test.hidden && result?.actual != null) {
            details.push(`Actual: ${typeof result.actual === "string" ? result.actual : JSON.stringify(result.actual)}`);
          }
          return (
            <li key={test.id} className="test-case">
              <span className={`test-chip ${passed === undefined ? "" : passed ? "pass" : "fail"}`}>
                {passed === undefined ? "•" : passed ? <Check size={12} /> : <X size={12} />} {label}
              </span>
              <span className="test-case-desc">
                <strong>{label}</strong>
                {details.length > 0 && (
                  <small>{details.map((detail, detailIndex) => (
                    <span key={detail}>{detailIndex > 0 ? " · " : ""}<code>{detail}</code></span>
                  ))}</small>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {(problem.requiredFunction || bannedTerms.length > 0) && (
        <div className="chips">
          {problem.requiredFunction && <span className="chip">Required function: {problem.requiredFunction}</span>}
          {bannedTerms.length > 0 && <span className="chip bad">Detected banned terms: {bannedTerms.join(", ")}</span>}
        </div>
      )}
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
