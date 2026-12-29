import { useMemo, useRef, useState } from "react";
import { Archive, ArrowLeft, Check, ChevronLeft, ChevronRight, Eye, FileArchive, FileCode2, FolderTree, LoaderCircle, MessageSquareText, Search, Upload, Users } from "lucide-react";
import { RubricBreakdown, TestCaseList } from "./ProblemPanel";
import CodeViewer from "./CodeViewer";
import { apiUrl } from "../api";
import { gradingSourceLabel, gradingStatusLabel } from "../gradingSource";

// Per-question detail for a student: prefer the backend questions
// array, fall back to grade.question_results (older backend deploy).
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
    evaluator_provider: r.evaluator_provider,
    evaluator_model: r.evaluator_model,
  }));
}

// Main Teacher interface: faculty uploads ONE zip with all submissions,
// then an evaluation dashboard for every student, with the teacher review
// message + marking panel in the right sidebar.
export default function TeacherDashboard({ onToast }) {
  const [students, setStudents] = useState([]);
  const [selectedRegno, setSelectedRegno] = useState("");
  const [zipName, setZipName] = useState("");
  const [batchNotice, setBatchNotice] = useState(null);
  const [evaluating, setEvaluating] = useState(false);
  const [teacherMarks, setTeacherMarks] = useState("");
  const [questionMarks, setQuestionMarks] = useState({}); // qid -> teacher marks for that question
  const [reviewComment, setReviewComment] = useState("");
  const [view, setView] = useState("batch"); // "batch" dashboard | "student" individual work
  const [batchPage, setBatchPage] = useState("upload"); // page 1: upload ZIP, page 2: dashboard
  const inputRef = useRef(null);
  // The rubric is provided by the teacher, not defined by the website:
  // upload a rubric file or paste it. Optional — without one, the rubric
  // section inside each submission PDF (or the default) is used.
  const [rubricFile, setRubricFile] = useState(null);
  const [rubricText, setRubricText] = useState("");
  const [studentQuery, setStudentQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("All submissions");

  const selected = students.find((s) => s.regno === selectedRegno) || students[0] || null;
  const selectedQuestions = questionsOf(selected);
  const isMulti = selectedQuestions.length > 1;
  // Teacher total = sum of per-question teacher marks (automatic marks where
  // the teacher left a question untouched).
  const questionTeacherTotal = isMulti
    ? selectedQuestions.reduce((sum, q) => {
        const v = questionMarks[q.id];
        return sum + (v === "" || v == null ? q.marks : Number(v) || 0);
      }, 0)
    : null;
  const anyQuestionChanged = isMulti && selectedQuestions.some((q) => {
    const v = questionMarks[q.id];
    return v !== "" && v != null && Number(v) !== q.marks;
  });
  const totalTokens = useMemo(
    () => students.reduce((sum, s) => sum + s.tokens.input + s.tokens.output, 0),
    [students],
  );
  const average = students.length
    ? (students.reduce((sum, s) => sum + (s.teacherMarks ?? s.llmMarks), 0) / students.length).toFixed(1)
    : "—";
  const awaiting = students.filter((s) => s.status === "Needs review").length;
  const visibleStudents = students.filter((student) => {
    const query = studentQuery.trim().toLowerCase();
    const matchesQuery = !query || `${student.regno} ${student.name} ${student.feedback} ${student.reviewComment}`.toLowerCase().includes(query);
    const storedFilterStatus = statusFilter === "Auto graded" ? "LLM graded" : statusFilter;
    const matchesStatus = statusFilter === "All submissions" || student.status === storedFilterStatus;
    return matchesQuery && matchesStatus;
  });

  function selectStudent(student) {
    setSelectedRegno(student.regno);
    setTeacherMarks(student.teacherMarks ?? "");
    setQuestionMarks(student.teacherQuestionMarks || {});
    setReviewComment(student.reviewComment || "");
  }

  function openStudent(student) {
    selectStudent(student);
    setView("student");
  }

  const selectedIndex = selected ? students.findIndex((s) => s.regno === selected.regno) : -1;
  function stepStudent(delta) {
    const next = students[selectedIndex + delta];
    if (next) selectStudent(next);
  }

  async function handleZip(file) {
    if (!file) return;
    setBatchNotice(null);
    if (!file.name.toLowerCase().endsWith(".zip")) {
      setBatchNotice({
        type: "error",
        message: "Choose a ZIP file containing the class submissions.",
      });
      return;
    }
    setZipName(`${file.name} · ${(file.size / 1024 / 1024).toFixed(2)} MB`);
    setEvaluating(true);
    let completed = false;
    try {
      const form = new FormData();
      form.append("file", file);
      if (rubricFile) form.append("rubric_file", rubricFile);
      if (rubricText.trim()) form.append("rubric_text", rubricText.trim());
      const res = await fetch(apiUrl("/api/batch-submissions"), { method: "POST", body: form });
      const responseText = await res.text();
      let payload = null;
      try { payload = responseText ? JSON.parse(responseText) : null; } catch { /* handled below */ }
      if (!res.ok) {
        const detail = payload?.detail;
        if (Array.isArray(detail?.errors) && detail.errors.length) {
          setBatchNotice({
            type: "error",
            message: "No PDFs were graded. Fix the issues below and upload the ZIP again.",
            errors: detail.errors,
          });
          return;
        }
        const message = typeof detail === "string" ? detail : detail?.message;
        throw new Error(message || `Batch evaluation failed (HTTP ${res.status}). Start the backend on port 8011 or redeploy the latest backend.`);
      }
      if (!payload) throw new Error("The batch endpoint returned an empty response.");
      if (Array.isArray(payload.students) && payload.students.length) {
        setStudents(payload.students);
        selectStudent(payload.students[0]);
        completed = true;
        if (payload.errors?.length) {
          setBatchNotice({
            type: "warning",
            message: `${payload.errors.length} PDF${payload.errors.length === 1 ? "" : "s"} could not be graded. Fix the listed files and upload the ZIP again.`,
            errors: payload.errors,
          });
        }
      } else {
        throw new Error("No students returned");
      }
    } catch (error) {
      setBatchNotice({
        type: "error",
        message: error.message || "Batch evaluation failed. Check the ZIP and try again.",
      });
    } finally {
      setTimeout(() => {
        setEvaluating(false);
        if (completed) { setBatchPage("dashboard"); setView("batch"); }
      }, 900);
    }
  }

  function saveTeacherMarking(acceptLlm) {
    // Multi-question: teacher marks each question; total is their sum.
    // Single-question: one total input, as before.
    let marks;
    let savedQuestionMarks = selected.teacherQuestionMarks || {};
    if (acceptLlm) {
      marks = selected.llmMarks;
      savedQuestionMarks = {};
      setQuestionMarks({});
    } else if (isMulti) {
      for (const q of selectedQuestions) {
        const v = questionMarks[q.id];
        if (v !== "" && v != null && (Number(v) < 0 || Number(v) > q.maxMarks)) {
          onToast?.({ type: "error", message: `Enter ${q.label.toUpperCase()} marks between 0 and ${q.maxMarks}.` });
          return;
        }
      }
      savedQuestionMarks = Object.fromEntries(
        selectedQuestions.map((q) => {
          const v = questionMarks[q.id];
          return [q.id, v === "" || v == null ? q.marks : Number(v)];
        }),
      );
      marks = Math.round(Object.values(savedQuestionMarks).reduce((a, b) => a + b, 0) * 10) / 10;
    } else {
      marks = Number(teacherMarks);
      if (teacherMarks === "" || marks < 0 || marks > selected.maxMarks) {
        onToast?.({ type: "error", message: `Enter teacher marks between 0 and ${selected.maxMarks}.` });
        return;
      }
    }
    if (marks !== selected.llmMarks && !reviewComment.trim()) {
      onToast?.({ type: "error", message: "Add a comment explaining why the marks were changed." });
      return;
    }
    setStudents((rows) => rows.map((s) => s.regno === selected.regno
      ? { ...s, teacherMarks: marks, teacherQuestionMarks: savedQuestionMarks, reviewComment, status: "Teacher marked" }
      : s));
    // Persist so the student sees teacher marking on their own lookup.
    fetch(apiUrl(`/api/students/${selected.regno}/teacher-marking`), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ teacherMarks: marks, teacherQuestionMarks: savedQuestionMarks, reviewComment }),
    }).then((res) => {
      if (!res.ok) onToast?.({ type: "error", message: "Marks saved here, but could not reach the backend — student lookup may not show them yet." });
    }).catch(() => {
      onToast?.({ type: "error", message: "Marks saved here, but could not reach the backend — student lookup may not show them yet." });
    });
    onToast?.({ type: "success", message: marks === selected.llmMarks
      ? `Teacher marking saved for ${selected.regno}`
      : `Marks changed ${selected.llmMarks} → ${marks} for ${selected.regno}, with your comment` });
  }

  return (
    <section className="stack">
      <nav className="batch-steps" aria-label="Batch evaluation steps">
        <button type="button" className={batchPage === "upload" ? "is-active" : ""} onClick={() => setBatchPage("upload")}>
          <span>1</span> Upload submissions
        </button>
        <span className="batch-steps-arrow" aria-hidden="true">→</span>
        <button type="button" className={batchPage === "dashboard" ? "is-active" : ""}
          disabled={!students.length}
          title={students.length ? "Evaluation dashboard" : "Grade a submission first — the dashboard opens after grading"}
          onClick={() => { if (students.length) setBatchPage("dashboard"); }}>
          <span>2</span> Evaluation dashboard
        </button>
      </nav>

      {batchNotice && (
        <div
          className={`alert ${batchNotice.type === "warning" ? "alert-warn" : "alert-error"}`}
          role={batchNotice.type === "warning" ? "status" : "alert"}
        >
          <strong>{batchNotice.message}</strong>
          {batchNotice.errors?.length > 0 && (
            <details className="upload-issue-details">
              <summary>
                {batchNotice.errors.length === 1
                  ? "Show the affected PDF"
                  : `Show ${batchNotice.errors.length} affected PDFs`}
              </summary>
              <ul className="upload-issue-list">
                {batchNotice.errors.map((issue, index) => (
                  <li key={`${issue.filename || "submission"}-${index}`}>
                    {issue.filename ? `${issue.filename}: ` : ""}
                    {typeof issue.error === "string"
                      ? issue.error
                      : JSON.stringify(issue.error)}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {batchPage === "upload" && (
      <>
      <div className="intro teacher-intro">
        <div className="intro-kicker"><Archive size={14} /> Batch evaluation</div>
        <h1>Upload the class submissions</h1>
        <p>Put every student's PDF in one ZIP, named by registration number (for example <code>25BCE2341.pdf</code>). You'll get the full class dashboard after grading.</p>
      </div>

      <section className="card upload-card batch-upload-card"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); if (!evaluating) handleZip(e.dataTransfer.files[0]); }}>
        <button className="drop-zone zip-zone" type="button" disabled={evaluating}
          onClick={() => inputRef.current?.click()}>
          <span className="upload-icon">{evaluating ? <LoaderCircle className="spin" size={26} /> : <Upload size={26} />}</span>
          <span className="drop-title">{evaluating ? "Evaluating all submissions…" : "Drop the submissions ZIP here"}</span>
          <span className="drop-hint">{evaluating ? "Grading every student, then opening the dashboard…" : "or click to browse · one .zip for the whole class"}</span>
          {zipName && (
            <span className="selected-file"><FileArchive size={14} /> {zipName}</span>
          )}
        </button>
        <input ref={inputRef} type="file" accept=".zip,application/zip" hidden
          onChange={(e) => { handleZip(e.target.files?.[0]); e.target.value = ""; }} />
        <div className="upload-meta" aria-label="Supported submissions">
          <span>Python</span><span>C</span><span>C++</span><span>Java</span>
          <small>PDFs with selectable text — scanned pages need OCR.</small>
        </div>
      </section>

      <section className="card">
        <div className="card-title">
          <h2>Rubric (provided by you)</h2>
          <span className="badge">Optional</span>
        </div>
        <p className="muted small">The rubric comes from the teacher, not this website. Upload your rubric file or paste it below — every submission is graded against it. Leave both empty to use the rubric section inside each submission PDF.</p>
        <div className="field">
          <label htmlFor="rubric-file">Rubric file (.txt, .md, .json or .pdf)</label>
          <input id="rubric-file" type="file" accept=".txt,.md,.json,.pdf"
            onChange={(e) => setRubricFile(e.target.files?.[0] || null)} />
          {rubricFile && <small className="muted">{rubricFile.name}</small>}
        </div>
        <div className="field">
          <label htmlFor="rubric-text">Or paste the rubric</label>
          <textarea id="rubric-text" rows={5} value={rubricText}
            onChange={(e) => setRubricText(e.target.value)}
            placeholder={"Correctness: 6\nCorrect syntax: 1.5\nRequired functions used: 1.5\nWhitelist terms used: 1"} />
        </div>
      </section>

      <div className="batch-upload-guide">
        <section className="card">
          <div className="card-title"><h2><FolderTree size={17} /> What's inside the ZIP</h2></div>
          <pre className="zip-tree">{`submissions.zip
├── 25BCE2341.pdf
├── 25BCE2342.pdf
├── 25BCE2343.pdf
└── …one PDF per student`}</pre>
          <p className="muted small">Name every PDF by registration number — year + branch + number, like <code>25BCE2341.pdf</code>. That's how each result reaches the right student.</p>
        </section>
        <section className="card">
          <div className="card-title"><h2><Users size={17} /> What happens next</h2></div>
          <ol className="batch-next-steps">
            <li><strong>Automatic grading evaluates every submission</strong><span>Review rubric marks, test results and feedback in one class dashboard.</span></li>
            <li><strong>You scan the dashboard</strong><span>Regno, marks, status and feedback for the whole class.</span></li>
            <li><strong>You review who needs it</strong><span>Open View work, change marks, and comment why.</span></li>
          </ol>
        </section>
      </div>

      </>
      )}

      {batchPage === "dashboard" && (
      <>
      <div className="dashboard-page-head">
        <div>
          <p className="dashboard-overline">TEACHING / PROGRAMMING ASSESSMENT</p>
          <h1>Assessment desk</h1>
          <p className="muted">{zipName ? `Batch: ${zipName}` : "Review evaluated submissions and teacher feedback."}</p>
        </div>
        <button type="button" className="btn btn-outline" onClick={() => setBatchPage("upload")}>
          <Upload size={14} /> Upload another ZIP
        </button>
      </div>

      {students.length > 0 ? (
      <>
      <div className="stats">
        <div className="stat"><span>SUBMISSIONS</span><strong>{students.length}</strong><small>evaluated in this batch</small></div>
        <div className="stat"><span>CLASS AVERAGE</span><strong>{average}<i>/{students[0]?.maxMarks ?? 10}</i></strong><small>teacher marks where saved</small></div>
        <div className={`stat${awaiting ? " stat-needs-review" : ""}`}><span>NEEDS YOUR EYE</span><strong>{awaiting}</strong><small>{awaiting ? "flagged for teacher review" : "nothing waiting for review"}</small></div>
        <div className="stat"><span>PROCESSING</span><strong>{totalTokens.toLocaleString()}</strong><small>tokens used across the batch</small></div>
      </div>

      <div className={`dashboard-layout${view === "batch" ? " is-single" : ""}`}>
        <div className="dashboard-main stack">
          {view === "student" ? (
            <>
              <section className="card">
                <div className="student-detail-head">
                  <button type="button" className="btn btn-outline btn-small" onClick={() => setView("batch")}>
                    <ArrowLeft size={13} /> Back to batch
                  </button>
                  <span className="student-stepper">
                    <button type="button" className="btn btn-outline btn-small" disabled={selectedIndex <= 0} onClick={() => stepStudent(-1)}>
                      <ChevronLeft size={13} /> Prev
                    </button>
                    <span className="muted small">{selectedIndex + 1} of {students.length}</span>
                    <button type="button" className="btn btn-outline btn-small" disabled={selectedIndex >= students.length - 1} onClick={() => stepStudent(1)}>
                      Next <ChevronRight size={13} />
                    </button>
                  </span>
                </div>
                <div className="card-title">
                  <h2>{selected.regno} · {selected.name}</h2>
                  <span className="badge badge-good">{selected.teacherMarks ?? selected.llmMarks}/{selected.maxMarks} marks</span>
                </div>
                <p className="muted">
                  {gradingStatusLabel(selected.status)} · {gradingSourceLabel(selected)} score {selected.llmMarks}/{selected.maxMarks}
                  {selected.teacherMarks != null && <> · Teacher {selected.teacherMarks}/{selected.maxMarks}</>}
                  {" "}· {(selected.tokens.input + selected.tokens.output).toLocaleString()} tokens
                </p>
                {(selectedQuestions.length > 1) ? (
                  <>
                    <h3 className="section-title"><FileCode2 size={15} /> Submitted work · {selected.submission?.fileName} · {selectedQuestions.length} questions</h3>
                    {selectedQuestions.map((q) => (
                      <div key={q.id} className="question-block">
                        <div className="card-title">
                          <h3>{q.label.toUpperCase()}. {q.title}</h3>
                          <span className="badge badge-good">
                            {selected.teacherQuestionMarks?.[q.id] != null && selected.teacherQuestionMarks[q.id] !== q.marks
                              ? <>Teacher {selected.teacherQuestionMarks[q.id]}/{q.maxMarks} · Auto {q.marks}</>
                              : <>{q.marks}/{q.maxMarks} marks</>}
                          </span>
                        </div>
                        {q.prompt && <p className="muted">{q.prompt}</p>}
                        {q.code && <CodeViewer code={q.code} language={q.language} />}
                        <p className="muted small">Tests: {q.testsPassed}/{q.testsTotal} passed</p>
                        <TestCaseList
                          testCases={q.testCases}
                          testResults={q.testResults}
                          problem={{
                            title: q.title,
                            description: q.prompt,
                            requiredFunction: q.requiredFunction,
                            bannedTerms: q.bannedTerms,
                          }}
                        />
                        <RubricBreakdown criteria={q.rubricBreakdown} />
                        {q.feedback && <div className="feedback"><p>{q.feedback}</p></div>}
                      </div>
                    ))}
                  </>
                ) : (
                  <>
                    <h3 className="section-title"><FileCode2 size={15} /> Submitted work · {selected.submission?.fileName} · {selected.submission?.language}</h3>
                    <CodeViewer code={selected.submission?.code} language={selected.submission?.language} />
                    <h3 className="section-title">Rubric breakdown</h3>
                    <RubricBreakdown student={selected} />
                    <h3 className="section-title">Automated feedback</h3>
                    <div className="feedback"><p>{selected.feedback}</p></div>
                  </>
                )}
                {selected.reviewComment && (
                  <>
                    <h3 className="section-title">Teacher review comment</h3>
                    <div className="feedback"><p>{selected.reviewComment}</p></div>
                  </>
                )}
              </section>

              {!(selectedQuestions.length > 1) && <TestCaseList student={selected} />}
            </>
          ) : (
          <>
          <section className="card">
            <div className="ledger-head">
              <div><p className="ledger-label">CLASS REGISTER</p><h2>Submissions</h2></div>
              <span className="ledger-count">{visibleStudents.length} of {students.length}</span>
            </div>
            <div className="ledger-tools">
              <label className="ledger-search"><Search size={16} /><span className="sr-only">Search students and feedback</span><input value={studentQuery} onChange={(event) => setStudentQuery(event.target.value)} placeholder="Find student, ID or feedback" /></label>
              <div className="ledger-filters" role="group" aria-label="Filter submissions by status">
                {["All submissions", "Needs review", "Teacher marked", "Auto graded"].map((status) => <button type="button" key={status} className={statusFilter === status ? "is-active" : ""} aria-pressed={statusFilter === status} onClick={() => setStatusFilter(status)}>{status}{status === "Needs review" && awaiting > 0 ? <b>{awaiting}</b> : null}</button>)}
              </div>
            </div>
            <div className="table-wrap">
              <table className="dashboard-table">
                <thead>
                  <tr><th>Reg. no.</th><th>Marks</th><th>Status</th><th>Feedback / review comment</th><th>Tokens</th><th>Work</th></tr>
                </thead>
                <tbody>
                  {visibleStudents.map((s) => (
                    <tr key={s.regno} className={s.regno === selected.regno ? "is-selected" : ""}
                      onClick={() => selectStudent(s)}>
                      <td><strong>{s.regno}</strong><small>{s.name}</small></td>
                      <td>
                        <strong>{s.teacherMarks ?? s.llmMarks}/{s.maxMarks}</strong>
                        <small>{s.teacherMarks != null ? `Teacher · Auto ${s.llmMarks}` : "Auto"}</small>
                      </td>
                      <td><span className={`badge ${s.status === "Teacher marked" ? "badge-good" : s.status === "Needs review" ? "badge-warn" : ""}`}>{gradingStatusLabel(s.status)}</span></td>
                      <td className="feedback-cell">{s.reviewComment || s.feedback}</td>
                      <td>{(s.tokens.input + s.tokens.output).toLocaleString()}</td>
                      <td>
                        <button type="button" className="btn btn-outline btn-small"
                          onClick={(e) => { e.stopPropagation(); openStudent(s); }}>
                          <Eye size={13} /> View work
                        </button>
                      </td>
                    </tr>
                  ))}
                  {visibleStudents.length === 0 && <tr><td colSpan="6" className="ledger-empty">No submissions match. Clear the search or choose another status.</td></tr>}
                </tbody>
              </table>
            </div>
            <p className="muted small">Click View work to open a student's submission, evaluation and teacher review.</p>
          </section>

          </>
          )}
        </div>

        {view === "student" && (
        <aside className="review-sidebar card" aria-label="Teacher review">
          <div className="card-title">
            <h2><MessageSquareText size={17} /> Teacher review</h2>
            <span className="badge">{selected.regno}</span>
          </div>
          <p className="muted">{selected.name} · {gradingSourceLabel(selected)} score <strong>{selected.llmMarks}/{selected.maxMarks}</strong>
            {selected.teacherMarks != null && <> · Teacher marks <strong>{selected.teacherMarks}/{selected.maxMarks}</strong></>}</p>



          <h3 className="section-title">Change marks</h3>
          <p className="muted small">{isMulti
            ? "Mark each question separately — the total updates as you type. Comment on why anything changed."
            : "Change the marks here and comment on why. The dashboard and student view update on save."}</p>
          {isMulti ? (
            <>
              {selectedQuestions.map((q) => (
                <label key={q.id} className="field">
                  {q.label.toUpperCase()}. {q.title} (0–{q.maxMarks}) · Auto {q.marks}
                  <input type="number" min="0" max={q.maxMarks} step="0.5"
                    value={questionMarks[q.id] ?? ""}
                    onChange={(e) => setQuestionMarks((m) => ({ ...m, [q.id]: e.target.value }))}
                    placeholder={`Automatic grade: ${q.marks}`} />
                </label>
              ))}
              <p className="teacher-total">
                Teacher total <strong>{Math.round(questionTeacherTotal * 10) / 10}/{selected.maxMarks}</strong>
                <span className="muted"> · Automatic total {selected.llmMarks}/{selected.maxMarks}</span>
              </p>
            </>
          ) : (
            <label className="field">
              Teacher marks (0–{selected.maxMarks})
              <input type="number" min="0" max={selected.maxMarks} step="0.5" value={teacherMarks}
                onChange={(e) => setTeacherMarks(e.target.value)} placeholder={`Automatic grade: ${selected.llmMarks}`} />
            </label>
          )}
          <label className="field">
            Review comment — why were the marks changed?
            <textarea rows="4" value={reviewComment} onChange={(e) => setReviewComment(e.target.value)}
              placeholder="e.g. Empty-list case explained in viva, +1 mark…" />
          </label>
          {isMulti && anyQuestionChanged && (
            <div className="alert alert-warn">
              Total will change {selected.llmMarks} → {Math.round(questionTeacherTotal * 10) / 10}. A comment explaining the change is required.
            </div>
          )}
          {!isMulti && teacherMarks !== "" && Number(teacherMarks) !== selected.llmMarks && (
            <div className="alert alert-warn">
              Marks will change {selected.llmMarks} → {teacherMarks}. A comment explaining the change is required.
            </div>
          )}
          <div className="review-actions">
            <button type="button" className="btn btn-primary" onClick={() => saveTeacherMarking(false)}>
              <Check size={14} /> Save marks &amp; comment
            </button>
            <button type="button" className="btn btn-outline" onClick={() => saveTeacherMarking(true)}>
              Keep automatic marks ({selected.llmMarks})
            </button>
          </div>
        </aside>
        )}
      </div>
      </>
      ) : null}
      </>
      )}
    </section>
  );
}
