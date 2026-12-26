import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Code2, Moon, Printer, ShieldCheck, Sparkles, Sun, Target, XCircle } from "lucide-react";
import { PIPELINE_STAGES } from "./contracts";
import UploadCard from "./components/UploadCard";
import PipelineProgress from "./components/PipelineProgress";
import ResultSummary from "./components/ResultSummary";
import QuestionCard from "./components/QuestionCard";
import ExtractedSections from "./components/ExtractedSections";
import ReviewQueue from "./components/ReviewQueue";
import SubmissionDetails from "./components/SubmissionDetails";

function Toast({ toast }) {
  if (!toast) return null;
  const Icon = toast.type === "error" ? XCircle : CheckCircle2;
  return (
    <div className={`toast ${toast.type}`} role={toast.type === "error" ? "alert" : "status"}><Icon size={16} /> {toast.message}</div>
  );
}

export default function App() {
  const [role, setRole] = useState("student");
  const [teacherTab, setTeacherTab] = useState("queue");
  const [result, setResult] = useState(null);
  const [grade, setGrade] = useState(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [stage, setStage] = useState(0);
  const [reviewQueue, setReviewQueue] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [toast, setToast] = useState(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [backendStatus, setBackendStatus] = useState("checking");
  const [teacherDataError, setTeacherDataError] = useState(false);
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "light");
  const [themeMenuOpen, setThemeMenuOpen] = useState(false);
  const resultsRef = useRef(null);
  const themeMenuRef = useRef(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("grading-theme", theme); } catch { /* private mode */ }
    document.querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "dark" ? "#0f0f10" : theme === "exam" ? "#FFF6E5" : "#f6f1e7");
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
    fetch("/api/health")
      .then((res) => { if (!cancelled) setBackendStatus(res.ok ? "online" : "offline"); })
      .catch(() => { if (!cancelled) setBackendStatus("offline"); });
    return () => { cancelled = true; };
  }, []);

  async function refreshTeacherData() {
    try {
      const [q, a] = await Promise.all([fetch("/api/review-queue"), fetch("/api/analytics")]);
      if (!q.ok || !a.ok) throw new Error("Teacher data unavailable");
      setReviewQueue(await q.json());
      setAnalytics(await a.json());
      setTeacherDataError(false);
      setBackendStatus("online");
    } catch {
      setTeacherDataError(true);
      setBackendStatus("offline");
    }
  }

  async function decideReview(item, body) {
    try {
      const res = await fetch(`/api/review-queue/${item.id}/override`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error();
      setToast({ type: "success", message: body.action === "accept" ? "Grade accepted" : "Override saved" });
      refreshTeacherData();
    } catch {
      setToast({ type: "error", message: "Couldn't save the decision. Try again." });
    }
  }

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
      const res = await fetch("/api/submissions", { method: "POST", body: form });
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
      refreshTeacherData();
    } catch (e) {
      setError(e.message === "Failed to fetch"
        ? "The grading service is unavailable. Start the backend and try again." : e.message);
    } finally {
      setIsLoading(false);
    }
  }

  function clearFile() { setResult(null); setGrade(null); setError(""); setSelectedFile(null); }

  const blocks = result?.code_blocks ?? [];
  const showGrader = role === "student" || teacherTab === "grade";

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
              {theme === "dark" ? <Moon size={16} /> : theme === "exam" ? <Target size={16} /> : <Sun size={16} />}
              <button type="button" className="theme-trigger" onClick={() => setThemeMenuOpen((open) => !open)} aria-haspopup="menu" aria-expanded={themeMenuOpen}>
                {theme === "exam" ? "Exam Hall" : theme[0].toUpperCase() + theme.slice(1)}
              </button>
              {themeMenuOpen && <div className="theme-menu" role="menu">
                {["light", "dark", "exam"].map((option) => (
                  <button key={option} type="button" role="menuitemradio" aria-checked={theme === option} className={theme === option ? "is-selected" : ""}
                    onClick={() => { setTheme(option); setThemeMenuOpen(false); }}>
                    {option === "exam" ? "Exam Hall" : option[0].toUpperCase() + option.slice(1)}
                  </button>
                ))}
              </div>}
            </div>
            <div className="segmented" role="tablist" aria-label="View as">
              {["student", "teacher"].map((r) => (
                <button key={r} type="button" role="tab" aria-selected={role === r}
                  className={role === r ? "is-active" : ""}
                  onClick={() => { setRole(r); if (r === "teacher") refreshTeacherData(); }}>
                  {r === "student" ? "Student" : "Teacher"}
                </button>
              ))}
            </div>
          </div>
        </div>
        {role === "teacher" && (
          <nav className="subnav" aria-label="Teacher sections">
            <div className="topbar-inner">
              {[["queue", `Review queue${reviewQueue.length ? ` (${reviewQueue.length})` : ""}`], ["grade", "Grade a submission"]].map(([id, label]) => (
                <button key={id} type="button" className={teacherTab === id ? "is-active" : ""} onClick={() => setTeacherTab(id)}>
                  {label}
                </button>
              ))}
            </div>
          </nav>
        )}
      </header>

      <main className="main">
        {role === "teacher" && teacherTab === "queue" && (
          <ReviewQueue items={reviewQueue} analytics={analytics} loadError={teacherDataError} onDecide={decideReview} />
        )}

        {showGrader && !result && !isLoading && (
          <div className="intro">
            <div className="intro-kicker"><Sparkles size={14} /> AI-assisted assessment workspace</div>
            <h1>Turn a submission into a clear next step.</h1>
            <p>Upload a PDF with your code and get a rubric-based score, test evidence, and feedback you can act on.</p>
            <div className="intro-highlights">
              <div><span className="highlight-icon"><ShieldCheck size={16} /></span><strong>Evidence-backed</strong><small>Tests and code analysis</small></div>
              <div><span className="highlight-icon"><Target size={16} /></span><strong>Rubric-aware</strong><small>Marks explained clearly</small></div>
              <div><span className="highlight-icon"><Sparkles size={16} /></span><strong>Actionable</strong><small>Practice what matters next</small></div>
            </div>
          </div>
        )}

        {showGrader && (
          <div className={`workspace${result ? " has-result result-ready" : ""}${isLoading ? " is-processing" : ""}`}>
            <aside className="side workflow-step" ref={resultsRef}>
              <UploadCard isLoading={isLoading} stageLabel={PIPELINE_STAGES[stage].label + "…"}
                error={error} result={result} graded={Boolean(grade)} selectedFile={selectedFile} onFile={processFile} onClear={clearFile} />
              {isLoading && <PipelineProgress activeStage={stage} />}
              {grade && <ResultSummary grade={grade} role={role} />}
            </aside>

            {result && (
              <div className="content results-content" aria-live="polite">
                <div className="result-transition" role="status">
                  <span className="result-transition-icon"><CheckCircle2 size={17} /></span>
                  <span className="result-transition-text"><strong>Assessment complete</strong><small>Your submission has been reviewed and the results are ready.</small></span>
                  <button type="button" className="btn btn-outline print-btn" onClick={() => window.print()}>
                    <Printer size={14} /> Print results
                  </button>
                </div>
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
              </div>
            )}
          </div>
        )}
      </main>
      <Toast toast={toast} />
    </div>
  );
}
