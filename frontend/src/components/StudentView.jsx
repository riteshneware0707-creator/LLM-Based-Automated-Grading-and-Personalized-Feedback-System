import { useState } from "react";
import { Eye, LoaderCircle, Search, TrendingUp } from "lucide-react";
import { REGNO_PATTERN, sampleBatchStudents } from "../mockData";
import { RubricBreakdown } from "./ProblemPanel";
import CodeViewer from "./CodeViewer";
import { apiUrl } from "../api";
import { gradingSourceLabel } from "../gradingSource";

// Student interface is view-only, end to end: the teacher grades the
// batch (automatic grading first, teacher marking after), results are stored on the
// backend, and the student fetches theirs by registration number from
// any computer. Sample data is only a labelled fallback when the
// backend has no result for that regno.
function questionsOf(student) {
  if (student?.questions?.length) return student.questions;
  return (student?.grade?.question_results || []).map((r, i) => ({
    id: r.question_label || `q${i + 1}`,
    label: r.question_label || `Q${i + 1}`,
    title: r.question_title || "",
    prompt: r.prompt || "",
    code: r.code || "",
    language: r.language || student?.submission?.language,
    marks: r.total_score,
    maxMarks: r.max_score,
    feedback: r.student_feedback || "",
    testsPassed: r.test_summary?.passed ?? 0,
    testsTotal: r.test_summary?.total ?? 0,
    rubricBreakdown: r.criterion_evaluations || [],
    evaluator_provider: r.evaluator_provider ?? student?.evaluator_provider,
    evaluator_model: r.evaluator_model ?? student?.evaluator_model,
  }));
}

export default function StudentView() {
  const [regno, setRegno] = useState("");
  const [student, setStudent] = useState(null);
  const [isSample, setIsSample] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function lookup(event) {
    event.preventDefault();
    const value = regno.trim().toUpperCase();
    if (!REGNO_PATTERN.test(value)) {
      setError("Enter a valid registration number like 25BCE2341 (year + branch + 4-digit number).");
      setStudent(null);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await fetch(apiUrl(`/api/students/${value}`));
      if (res.ok) {
        const payload = await res.json();
        setStudent(payload.student);
        setIsSample(false);
        return;
      }
      const sample = sampleBatchStudents.find((s) => s.regno === value);
      if (sample) {
        setStudent(sample);
        setIsSample(true);
        setError("No graded result on the server for this regno yet — showing labelled sample data.");
      } else {
        setStudent(null);
        setError(`No evaluated submission found for ${value} yet. Ask your faculty if the batch has been graded.`);
      }
    } catch {
      const sample = sampleBatchStudents.find((s) => s.regno === value);
      if (sample) {
        setStudent(sample);
        setIsSample(true);
        setError("Could not reach the backend — showing labelled sample data.");
      } else {
        setStudent(null);
        setError("Could not reach the backend. Check your connection and try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  const questions = student ? questionsOf(student) : [];
  const isMulti = questions.length > 1;
  const gradingSource = student ? gradingSourceLabel(student) : "Automated grading";
  const finalMarks = student ? (student.teacherMarks ?? student.llmMarks) : 0;
  const percent = student?.maxMarks ? Math.round((finalMarks / student.maxMarks) * 100) : 0;
  const testsPassed = questions.reduce((a, q) => a + (q.testsPassed || 0), 0);
  const testsTotal = questions.reduce((a, q) => a + (q.testsTotal || 0), 0);
  const weakest = isMulti
    ? [...questions].sort((a, b) => (a.marks / a.maxMarks) - (b.marks / b.maxMarks))[0]
    : null;
  const strongest = isMulti
    ? [...questions].sort((a, b) => (b.marks / b.maxMarks) - (a.marks / a.maxMarks))[0]
    : null;

  return (
    <section className="stack">
      <div className="intro teacher-intro">
        <div className="intro-kicker"><Eye size={14} /> Student view</div>
        <h1>Your result</h1>
        <p>Enter your registration number to see your marks, per-question analysis and feedback.</p>
        <form className="regno-form" onSubmit={lookup}>
          <input value={regno} onChange={(e) => setRegno(e.target.value.toUpperCase())}
            placeholder="25BCE2341" aria-label="Registration number" maxLength={10} />
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? <LoaderCircle size={15} className="spin" /> : <Search size={15} />} View result
          </button>
        </form>
        {error && <div className="alert alert-error" role="alert">{error}</div>}
      </div>

      {student && (
        <>
          <section className="card">
            <div className="card-title">
              <h2>{student.regno} · {student.name}{isSample ? " (sample)" : ""}</h2>
              <span className="badge badge-good">{finalMarks}/{student.maxMarks} marks · {percent}%</span>
            </div>
            <p className="muted">
              {student.teacherMarks != null
                ? `Teacher marks (${student.teacherMarks}/${student.maxMarks}) · ${gradingSource} score (${student.llmMarks}/${student.maxMarks}).`
                : `${gradingSource} score (${student.llmMarks}/${student.maxMarks}). Teacher review is still pending.`}
              {student.updatedAt && <> · Updated {new Date(student.updatedAt).toLocaleString()}</>}
            </p>
            {student.reviewComment && (
              <>
                <h3 className="section-title">Teacher review comment</h3>
                <div className="feedback"><p>{student.reviewComment}</p></div>
              </>
            )}
          </section>

          {isMulti && (
            <section className="card">
              <div className="card-title">
                <h2><TrendingUp size={17} /> Your analysis</h2>
                <span className="badge">{questions.length} questions</span>
              </div>
              <div className="stats">
                <div className="stat"><strong>{percent}%</strong><span>Overall score</span></div>
                <div className="stat"><strong>{testsPassed}/{testsTotal}</strong><span>Test cases passed</span></div>
                <div className="stat"><strong>{strongest.label.toUpperCase()}</strong><span>Strongest · {strongest.marks}/{strongest.maxMarks}</span></div>
                <div className="stat"><strong>{weakest.label.toUpperCase()}</strong><span>Focus next · {weakest.marks}/{weakest.maxMarks}</span></div>
              </div>
              <ul className="criteria">
                {questions.map((q) => {
                  const teacher = student.teacherQuestionMarks?.[q.id];
                  const shown = teacher ?? q.marks;
                  return (
                    <li key={q.id} className="criterion">
                      <div className="criterion-head">
                        <span className="criterion-title">{q.label.toUpperCase()}. {q.title}</span>
                        <strong>{shown}<small>/{q.maxMarks}</small></strong>
                      </div>
                      <div className="bar"><span className="full" style={{ width: `${q.maxMarks ? (shown / q.maxMarks) * 100 : 0}%` }} /></div>
                      <p className="muted small">Tests {q.testsPassed}/{q.testsTotal} passed{teacher != null && teacher !== q.marks ? ` · Teacher ${teacher}, automatic grade ${q.marks}` : ""}</p>
                    </li>
                  );
                })}
              </ul>
              {weakest.marks < weakest.maxMarks && (
                <p className="muted">Start with {weakest.label.toUpperCase()} ({weakest.title}) — that is where the most marks are waiting. Read its feedback below, fix the failing cases, and re-check the edge cases.</p>
              )}
            </section>
          )}

          <section className="card">
            <h2>{isMulti ? "Question by question" : "Your submission"}</h2>
            {isMulti ? questions.map((q) => {
              const teacher = student.teacherQuestionMarks?.[q.id];
              return (
                <div key={q.id} className="question-block">
                  <div className="card-title">
                    <h3>{q.label.toUpperCase()}. {q.title}</h3>
                    <span className="badge badge-good">
                      {teacher != null && teacher !== q.marks
                        ? <>Teacher {teacher}/{q.maxMarks} · Auto {q.marks}</>
                        : <>{q.marks}/{q.maxMarks} marks</>}
                    </span>
                  </div>
                  {q.prompt && <p className="muted">{q.prompt}</p>}
                  {q.code && <CodeViewer code={q.code} language={q.language} />}
                  <p className="muted small">Tests: {q.testsPassed}/{q.testsTotal} passed</p>
                  <RubricBreakdown criteria={q.rubricBreakdown} />
                  {q.feedback && <div className="feedback"><p>{q.feedback}</p></div>}
                </div>
              );
            }) : (
              <>
                {student.submission?.code && <CodeViewer code={student.submission.code} language={student.submission.language} />}
                <h3 className="section-title">Rubric breakdown</h3>
                <RubricBreakdown student={student} />
                <h3 className="section-title">Feedback</h3>
                <div className="feedback"><p>{student.feedback}</p></div>
              </>
            )}
            <p className="muted small">{(student.tokens.input + student.tokens.output).toLocaleString()} tokens used for grading ({student.tokens.input.toLocaleString()} input · {student.tokens.output.toLocaleString()} output).</p>
          </section>
        </>
      )}
    </section>
  );
}
