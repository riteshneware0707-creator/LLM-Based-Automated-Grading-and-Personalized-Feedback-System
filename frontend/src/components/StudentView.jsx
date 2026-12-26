import { useState } from "react";
import { Eye, Search } from "lucide-react";
import { REGNO_PATTERN, sampleBatchStudents } from "../mockData";
import { RubricBreakdown, TestCaseList } from "./ProblemPanel";

// Student interface is view-only: look up by registration number and see
// marks, feedback, test cases and correctness. No upload, no marking.
export default function StudentView() {
  const [regno, setRegno] = useState("25BCE2341");
  const [student, setStudent] = useState(sampleBatchStudents[0]);
  const [error, setError] = useState("");

  function lookup(event) {
    event.preventDefault();
    const value = regno.trim().toUpperCase();
    if (!REGNO_PATTERN.test(value)) {
      setError("Enter a valid registration number like 25BCE2341 (year + branch + 4-digit number).");
      setStudent(null);
      return;
    }
    const found = sampleBatchStudents.find((s) => s.regno === value);
    if (!found) {
      setError(`No evaluated submission found for ${value} yet. Ask your faculty if the batch has been graded.`);
      setStudent(null);
      return;
    }
    setError("");
    setStudent(found);
  }

  return (
    <section className="stack">
      <div className="intro teacher-intro">
        <div className="intro-kicker"><Eye size={14} /> Student view</div>
        <h1>Your result</h1>
        <p>Enter your registration number to see your marks and feedback.</p>
        <form className="regno-form" onSubmit={lookup}>
          <input value={regno} onChange={(e) => setRegno(e.target.value.toUpperCase())}
            placeholder="25BCE2341" aria-label="Registration number" maxLength={10} />
          <button type="submit" className="btn btn-primary"><Search size={15} /> View result</button>
        </form>
        {error && <div className="alert alert-error" role="alert">{error}</div>}
      </div>

      {student && (
        <>
          <section className="card">
            <div className="card-title">
              <h2>{student.regno} · {student.name}</h2>
              <span className="badge badge-good">{student.teacherMarks ?? student.llmMarks}/{student.maxMarks} marks</span>
            </div>
            <p className="muted">
              {student.teacherMarks != null
                ? `Teacher marked (${student.teacherMarks}/${student.maxMarks}) after LLM grading (${student.llmMarks}/${student.maxMarks}).`
                : `LLM graded (${student.llmMarks}/${student.maxMarks}). Teacher marking is still pending.`}
            </p>
            <h3 className="section-title">Feedback</h3>
            <div className="feedback"><p>{student.feedback}</p></div>
            {student.reviewComment && (
              <>
                <h3 className="section-title">Teacher review comment</h3>
                <div className="feedback"><p>{student.reviewComment}</p></div>
              </>
            )}
            <h3 className="section-title">Rubric breakdown</h3>
            <RubricBreakdown student={student} />
            <p className="muted small">{(student.tokens.input + student.tokens.output).toLocaleString()} tokens used for grading ({student.tokens.input.toLocaleString()} input · {student.tokens.output.toLocaleString()} output).</p>
          </section>
          <TestCaseList student={student} />
        </>
      )}
    </section>
  );
}
