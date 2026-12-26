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
export function RubricBreakdown({ student, rubric = markDistribution }) {
  if (!student) return null;
  const c = student.correctness;
  const maxFor = (key, fallback) => Number(rubric.find((r) => r.key === key)?.max ?? fallback) || 0;
  const rows = [
    { label: "Correctness", detail: `${c.testsPassed}/${c.testsTotal} test cases passed`, earned: maxFor("correctness", 6) * (c.testsPassed / c.testsTotal), max: maxFor("correctness", 6), ok: c.testsPassed === c.testsTotal },
    { label: "Syntax", detail: c.syntaxOk ? "Parses and runs" : "Syntax error", earned: c.syntaxOk ? maxFor("syntax", 1.5) : 0, max: maxFor("syntax", 1.5), ok: c.syntaxOk },
    { label: "Required functions", detail: `${c.functionsUsed}/${c.functionsRequired} used`, earned: maxFor("functions", 1.5) * (c.functionsUsed / c.functionsRequired), max: maxFor("functions", 1.5), ok: c.functionsUsed === c.functionsRequired },
    { label: "Whitelist terms", detail: c.whitelistOk ? "Used, no banned term" : "Banned term found", earned: c.whitelistOk ? maxFor("whitelist", 1) : 0, max: maxFor("whitelist", 1), ok: c.whitelistOk },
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
          <div className="bar"><span className="full" style={{ width: `${(r.earned / r.max) * 100}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

export const EvaluationBreakdown = RubricBreakdown;
