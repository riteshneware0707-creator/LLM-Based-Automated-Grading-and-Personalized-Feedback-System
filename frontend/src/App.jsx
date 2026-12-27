import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, CheckCircle2, Code2, MessageSquareText, Moon, Sparkles, Sun, Upload, XCircle } from "lucide-react";
import { PIPELINE_STAGES } from "./contracts";
import UploadCard from "./components/UploadCard";
import PipelineProgress from "./components/PipelineProgress";
import ResultSummary from "./components/ResultSummary";
import QuestionCard from "./components/QuestionCard";
import ExtractedSections from "./components/ExtractedSections";
import SubmissionDetails from "./components/SubmissionDetails";
import TeacherDashboard from "./components/TeacherDashboard";
import StudentView from "./components/StudentView";
import { apiUrl } from "./api";

function Toast({ toast }) {
  if (!toast) return null;
  const Icon = toast.type === "error" ? XCircle : CheckCircle2;
  return (
    <div className={`toast ${toast.type}`} role={toast.type === "error" ? "alert" : "status"}><Icon size={16} /> {toast.message}</div>
  );
}

export default function App() {
  const [role, setRole] = useState("teacher");
  const [teacherTab, setTeacherTab] = useState("batch");
  const [result, setResult] = useState(null);
  const [grade, setGrade] = useState(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [stage, setStage] = useState(0);
  const [toast, setToast] = useState(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [backendStatus, setBackendStatus] = useState("checking");
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  const [themeMenuOpen, setThemeMenuOpen] = useState(false);
  const [graderPage, setGraderPage] = useState("upload"); // page 1 upload, page 2 evaluation
  const [singleTeacherMarks, setSingleTeacherMarks] = useState("");
  const [singleReviewComment, setSingleReviewComment] = useState("");
  const [singleSavedMarks, setSingleSavedMarks] = useState(null);
  const resultsRef = useRef(null);
  const themeMenuRef = useRef(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("grading-theme", theme); } catch { /* private mode */ }
    document.querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "dark" ? "#101216" : "#F5F2EA");
  }, [theme]);

  useEffect(() => {
    if (!themeMenuOpen) return undefined;
    const close = (event) => {
      if (!themeMenuRef.current?.contains(event.target)) setThemeMenuOpen(false);
    };
    const closeOnEscape = (event) => { if (event.key === "Escape") setThemeMenuOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [themeMenuOpen]);

  // Stage label is cosmetic until the backend streams real progress.
  useEffect(() => {
    if (!isLoading) return undefined;
    setStage(0);
    const t = setInterval(() => setStage((s) => Math.min(s + 1, PIPELINE_STAGES.length - 1)), 700);
    return () => clearInterval(t);
  }, [isLoading]);

  useEffect(() => {
    if (grade) resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [grade]);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    let cancelled = false;
    fetch(apiUrl("/api/health"))
      .then((res) => { if (!cancelled) setBackendStatus(res.ok ? "online" : "offline"); })
      .catch(() => { if (!cancelled) setBackendStatus("offline"); });
    return () => { cancelled = true; };
  }, []);

  async function processFile(file) {
    if (!file) return;
    setError(""); setResult(null); setGrade(null); setSelectedFile(file);
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setError("Please select a PDF file.");
      return;
    }
    if (file.size > 20 * 1024 * 1024) {
      setError(`That PDF is ${(file.size / 1024 / 1024).toFixed(1)} MB. Please upload a PDF up to 20 MB.`);
      return;
    }
    if (file.size === 0) {
      setError("That PDF is empty. Please choose a different file.");
      return;
    }
    setIsLoading(true);
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await fetch(apiUrl("/api/submissions"), { method: "POST", body: form });
      // Some proxy/server failures return an empty body or HTML instead of JSON.
      // Reading the body safely keeps the UI from masking the actual error with
      // "Unexpected end of JSON input".
      const body = await res.text();
      let payload = null;
      try {
        payload = body ? JSON.parse(body) : null;
      } catch {
        payload = null;
      }
      if (!res.ok) {
        const detail = payload?.detail || payload?.message || body?.trim();
        throw new Error(detail || `Unable to grade this PDF (HTTP ${res.status}).`);
      }
      if (!payload) {
        throw new Error("The grading service returned an empty response. Check that the backend is running on port 8011.");
      }
      setBackendStatus("online");
      setResult(payload.extraction);
      setGrade(payload.grade);
      setSingleTeacherMarks(""); setSingleReviewComment(""); setSingleSavedMarks(null);
      setGraderPage("evaluation");
    } catch (e) {
      setError(e.message === "Failed to fetch"
        ? "The grading service is unavailable. Start the backend and try again." : e.message);
    } finally {
      setIsLoading(false);
    }
  }

  function clearFile() {
    setResult(null); setGrade(null); setError(""); setSelectedFile(null);
    setSingleTeacherMarks(""); setSingleReviewComment(""); setSingleSavedMarks(null);
    setGraderPage("upload");
  }

  function saveSingleMarking(keepLlm) {
    if (!grade) return;
    const marks = keepLlm ? grade.total_score : Number(singleTeacherMarks);
    if (!keepLlm && (singleTeacherMarks === "" || marks < 0 || marks > grade.max_score)) {
      setToast({ type: "error", message: `Enter teacher marks between 0 and ${grade.max_score}.` });
      return;
    }
    if (marks !== grade.total_score && !singleReviewComment.trim()) {
      setToast({ type: "error", message: "Add a comment explaining why the marks were changed." });
      return;
    }
    setSingleSavedMarks(marks);
    setToast({ type: "success", message: marks === grade.total_score
      ? "Teacher marking saved"
      : `Marks changed ${grade.total_score} → ${marks}, with your comment` });
  }

  const blocks = result?.code_blocks ?? [];
  const showGrader = role === "teacher" && teacherTab === "grade";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark" aria-label="Programming code"><Code2 size={21} /></span>
            <span className="brand-name">Automated Grading</span>
          </div>
          <div className="topbar-actions">
            <span className={`backend-status is-${backendStatus}`} role="status"
              title={backendStatus === "online" ? "Grading service is reachable" : backendStatus === "offline" ? "Start the backend, then refresh" : "Checking the grading service"}>
              <span className="backend-dot" aria-hidden="true" />
              {backendStatus === "online" ? "Service online" : backendStatus === "offline" ? "Service offline" : "Checking service"}
            </span>
            <div className="theme-picker" ref={themeMenuRef}>
              {theme === "dark" ? <Moon size={16} /> : <Sun size={16} />}
              <button type="button" className="theme-trigger" onClick={() => setThemeMenuOpen((open) => !open)} aria-haspopup="menu" aria-expanded={themeMenuOpen}>
                {theme === "dark" ? "Exam Hall Dark" : "Exam Hall Light"}
              </button>
              {themeMenuOpen && <div className="theme-menu" role="menu">
                {["light", "dark"].map((option) => (
                  <button key={option} type="button" role="menuitemradio" aria-checked={theme === option} className={theme === option ? "is-selected" : ""}
                    onClick={() => { setTheme(option); setThemeMenuOpen(false); }}>
                    {option === "dark" ? "Exam Hall Dark" : "Exam Hall Light"}
                  </button>
                ))}
              </div>}
            </div>
            <div className="segmented" role="tablist" aria-label="View as">
              {["student", "teacher"].map((r) => (
                <button key={r} type="button" role="tab" aria-selected={role === r}
                  className={role === r ? "is-active" : ""}
                  onClick={() => setRole(r)}>
                  {r === "student" ? "Student" : "Teacher"}
                </button>
              ))}
            </div>
          </div>
        </div>
        {role === "teacher" && (
          <nav className="subnav" aria-label="Teacher sections">
            <div className="topbar-inner">
              {[["batch", "Batch evaluation"], ["grade", "Grade a submission"]].map(([id, label]) => (
                <button key={id} type="button" className={teacherTab === id ? "is-active" : ""} onClick={() => setTeacherTab(id)}>
                  {label}
                </button>
              ))}
            </div>
          </nav>
        )}
      </header>

      <main className="main main-wide">
        {role === "student" && <StudentView />}
        {role === "teacher" && teacherTab === "batch" && (
          <TeacherDashboard onToast={setToast} />
        )}
        {showGrader && (
          <section className="stack">
            <nav className="batch-steps" aria-label="Grade a submission steps">
              <button type="button" className={graderPage === "upload" ? "is-active" : ""} onClick={() => setGraderPage("upload")}>
                <span>1</span> Upload submission
              </button>
              <span className="batch-steps-arrow" aria-hidden="true">→</span>
              <button type="button" className={graderPage === "evaluation" ? "is-active" : ""}
                disabled={!result} onClick={() => setGraderPage("evaluation")}>
                <span>2</span> Evaluation
              </button>
            </nav>

            {graderPage === "upload" && (
              <>
                <div className="intro teacher-intro">
                  <div className="intro-kicker"><Sparkles size={14} /> Grade a submission</div>
                  <h1>Upload a submission</h1>
                  <p>Upload one student's PDF. You'll see the evaluation next, where you can review and change the marks.</p>
                </div>
                <UploadCard isLoading={isLoading} stageLabel={PIPELINE_STAGES[stage].label + "…"}
                  error={error} result={null} graded={false} selectedFile={selectedFile} onFile={processFile} onClear={clearFile} />
                {isLoading && <PipelineProgress activeStage={stage} />}
                {result && !isLoading && (
                  <div className="review-actions">
                    <button type="button" className="btn btn-outline" onClick={() => setGraderPage("evaluation")}>
                      View evaluation →
                    </button>
                  </div>
                )}
              </>
            )}

            {graderPage === "evaluation" && result && (
              <>
                <div className="dashboard-page-head">
                  <div>
                    <h1>Evaluation</h1>
                    <p className="muted">{selectedFile?.name || "Submission"} · LLM {grade?.total_score}/{grade?.max_score}
                      {singleSavedMarks != null && <> · Teacher {singleSavedMarks}/{grade?.max_score}</>}</p>
                  </div>
                  <button type="button" className="btn btn-outline" onClick={clearFile}>
                    <Upload size={14} /> Grade another submission
                  </button>
                </div>

                <div className="dashboard-layout">
                  <div className="dashboard-main stack" aria-live="polite" ref={resultsRef}>
                    {grade && <ResultSummary grade={grade} role={role} />}
                    <SubmissionDetails metadata={result.submission_metadata} />
                    {blocks.length === 0 ? (
                      <div className="card empty">
                        <strong>No code block was detected.</strong>
                        <span>Try a PDF with selectable text. Scanned documents need OCR.</span>
                      </div>
                    ) : blocks.map((block, i) => (
                      <QuestionCard key={`${i}-${block.code.slice(0, 20)}`} block={block} theme={theme}
                        grade={grade?.question_results?.[i] || (i === 0 ? grade : null)}
                        analysis={grade?.question_results?.[i]?.static_analysis ||
                          (i === 0 ? grade?.static_analysis || result.static_analysis : null)} />
                    ))}
                    <ExtractedSections sections={result.sections} />
                    <div className="review-actions">
                      <button type="button" className="btn btn-outline btn-small" onClick={() => setGraderPage("upload")}>
                        <ArrowLeft size={13} /> Back to upload
                      </button>
                    </div>
                  </div>

                  {grade && (
                    <aside className="review-sidebar card" aria-label="Teacher review">
                      <div className="card-title">
                        <h2><MessageSquareText size={17} /> Teacher review</h2>
                        <span className="badge">LLM {grade.total_score}/{grade.max_score}</span>
                      </div>
                      <h3 className="section-title">Change marks</h3>
                      <p className="muted small">Change the marks here and comment on why.</p>
                      <label className="field">
                        Teacher marks (0–{grade.max_score})
                        <input type="number" min="0" max={grade.max_score} step="0.5" value={singleTeacherMarks}
                          onChange={(e) => setSingleTeacherMarks(e.target.value)} placeholder={`LLM gave ${grade.total_score}`} />
                      </label>
                      <label className="field">
                        Review comment — why were the marks changed?
                        <textarea rows="4" value={singleReviewComment} onChange={(e) => setSingleReviewComment(e.target.value)}
                          placeholder="Required if marks differ from the LLM…" />
                      </label>
                      {singleTeacherMarks !== "" && Number(singleTeacherMarks) !== grade.total_score && (
                        <div className="alert alert-warn">
                          Marks will change {grade.total_score} → {singleTeacherMarks}. A comment explaining why is required.
                        </div>
                      )}
                      <div className="review-actions">
                        <button type="button" className="btn btn-primary" onClick={() => saveSingleMarking(false)}>
                          <Check size={14} /> Save marks &amp; comment
                        </button>
                        <button type="button" className="btn btn-outline" onClick={() => saveSingleMarking(true)}>
                          Keep LLM marks ({grade.total_score})
                        </button>
                      </div>
                      {singleSavedMarks != null && (
                        <div className="alert alert-warn">Teacher marked: {singleSavedMarks}/{grade.max_score}{singleReviewComment.trim() ? ` — ${singleReviewComment.trim()}` : ""}</div>
                      )}
                    </aside>
                  )}
                </div>
              </>
            )}
          </section>
        )}
      </main>
      <Toast toast={toast} />
    </div>
  );
}
