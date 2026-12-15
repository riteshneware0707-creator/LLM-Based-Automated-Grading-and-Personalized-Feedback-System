import { useEffect, useRef, useState } from "react";
import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";

// Bundle Monaco locally instead of loading from a CDN, so the viewer
// works offline and in restricted demo environments.
loader.config({ monaco });

// Warm dark editor theme that sits comfortably inside the beige UI.
monaco.editor.defineTheme("beige-dark", {
  base: "vs-dark",
  inherit: true,
  rules: [
    { token: "keyword", foreground: "e0a458" },
    { token: "string", foreground: "b5c48c" },
    { token: "number", foreground: "e8c07d" },
    { token: "comment", foreground: "9a8a72", fontStyle: "italic" },
    { token: "type", foreground: "d9b98a" },
  ],
  colors: {
    "editor.background": "#2b2118",
    "editor.foreground": "#efe6d4",
    "editor.lineHighlightBackground": "#352a1f",
    "editorLineNumber.foreground": "#8a775e",
    "editorLineNumber.activeForeground": "#e0c9a0",
    "editor.selectionBackground": "#5a4630",
  },
});

import {
  AlertTriangle,
  BarChart3,
  BookOpen,
  Check,
  Code2,
  FileText,
  FlaskConical,
  GraduationCap,
  LoaderCircle,
  MessageSquareText,
  Moon,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Sun,
  Target,
  Upload,
  X,
} from "lucide-react";
import { PIPELINE_STAGES, SECTION_TABS } from "./contracts";

function monacoLanguage(language) {
  const map = { cpp: "cpp", "c++": "cpp", js: "javascript", py: "python" };
  return map[language] || language || "plaintext";
}

function PipelineStepper({ activeStage }) {
  return (
    <ol className="pipeline" aria-label="Grading pipeline progress">
      {PIPELINE_STAGES.map((stage, index) => {
        const state =
          activeStage === -1
            ? "idle"
            : index < activeStage
              ? "done"
              : index === activeStage
                ? "active"
                : "idle";
        return (
          <li className={`pipeline-stage is-${state}`} key={stage.id}>
            <span className="pipeline-dot">
              {state === "done" ? <Check size={13} /> : stage.module}
            </span>
            <span className="pipeline-label">{stage.label}</span>
          </li>
        );
      })}
    </ol>
  );
}

function SectionsPanel({ sections }) {
  const [activeTab, setActiveTab] = useState("student_answer");
  if (!sections) return null;
  const active = SECTION_TABS.find((tab) => tab.id === activeTab);
  return (
    <section className="result-card">
      <div className="result-heading">
        <div>
          <h2>
            <FileText size={17} /> Extracted sections
          </h2>
          <p>Detected by Module 2 — the question, rubric and answer the grader worked from.</p>
        </div>
      </div>
      <div className="section-tabs" role="tablist">
        {SECTION_TABS.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={activeTab === tab.id}
            className={activeTab === tab.id ? "is-active" : ""}
            onClick={() => setActiveTab(tab.id)}
            type="button"
          >
            {tab.label}
            {!sections[tab.id] && <span className="tab-missing">missing</span>}
          </button>
        ))}
      </div>
      <pre className="section-body">
        {sections[active.id] || `No ${active.label.toLowerCase()} section was detected in this PDF.`}
      </pre>
    </section>
  );
}

function AnalysisChips({ analysis }) {
  if (!analysis) return null;
  const chips = [];
  if (analysis.syntax_ok) {
    chips.push(<span className="chip is-good" key="syntax"><ShieldCheck size={12} /> Syntax OK</span>);
  } else {
    chips.push(
      <span className="chip is-bad" key="syntax">
        <AlertTriangle size={12} /> Syntax error, line {analysis.syntax_error?.line}
      </span>,
    );
  }
  if (analysis.structural_similarity != null) {
    chips.push(
      <span className="chip" key="sim">
        <ScanSearch size={12} /> {Math.round(analysis.structural_similarity * 100)}% similar to reference
      </span>,
    );
  }
  if (analysis.has_loop) chips.push(<span className="chip" key="loop">Loop detected</span>);
  if (analysis.has_recursion) chips.push(<span className="chip" key="rec">Recursion detected</span>);
  if (!analysis.has_conditional && analysis.syntax_ok) {
    chips.push(<span className="chip is-warn" key="cond">No edge-case guard</span>);
  }
  (analysis.unused_variables || []).forEach((name) =>
    chips.push(<span className="chip is-warn" key={`unused-${name}`}>Unused: {name}</span>),
  );
  return <div className="analysis-chips">{chips}</div>;
}

function SubmissionDetails({ metadata }) {
  if (!metadata) return null;
  const details = [
    ["Student", metadata.student_name],
    ["Registration", metadata.registration_number],
    ["Submitted", metadata.submission_date],
    ["Marks in PDF", metadata.document_total_marks],
  ].filter(([, value]) => value);

  if (!details.length && !metadata.question_marks?.length) return null;

  return (
    <section className="result-card submission-details">
      {details.map(([label, value]) => (
        <div className="submission-detail" key={label}>
          <span>{label}</span>
          <strong>{value}</strong>
        </div>
      ))}
      {metadata.question_marks?.map((item) => (
        <div className="submission-detail" key={item.question}>
          <span>{item.question} · PDF marks</span>
          <strong>{item.awarded}/{item.maximum}</strong>
        </div>
      ))}
    </section>
  );
}

function CodeAssessment({ grade, title }) {
  if (!grade) return null;
  return (
    <section className="code-assessment" aria-label="Code assessment">
      <header>
        <strong>{title || "Question assessment"}</strong>
        <span>{grade.total_score}/{grade.max_score} marks</span>
      </header>
      {grade.criterion_evaluations.map((criterion) => (
        <article className="code-assessment-criterion" key={criterion.criterion_id}>
          <div className="code-assessment-title">
            <strong>{criterion.description}</strong>
            <span>{criterion.marks_awarded}/{criterion.max_marks}</span>
          </div>
          {criterion.errors.length ? (
            <ul>
              {criterion.errors.map((error) => <li key={error}>{error}</li>)}
            </ul>
          ) : (
            <p>{criterion.justification}</p>
          )}
        </article>
      ))}
      <div className="question-feedback">
        <strong>Feedback</strong>
        <p>{grade.student_feedback}</p>
      </div>
      {grade.weak_topics?.length > 0 && (
        <div className="question-practice">
          <strong><Target size={13} /> Practice next</strong>
          {grade.weak_topics.map((item) => (
            <p key={item.topic}><b>{item.topic}:</b> {item.suggestion}</p>
          ))}
        </div>
      )}
    </section>
  );
}

function ScoreRing({ percent, total, max }) {
  const radius = 49;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (percent / 100) * circumference;
  return (
    <div className="score-ring" aria-label={`Score ${total} of ${max}, ${percent} percent`}>
      <svg width="118" height="118" viewBox="0 0 118 118">
        <circle className="score-ring-track" cx="59" cy="59" r={radius} />
        <circle
          className="score-ring-value"
          cx="59"
          cy="59"
          r={radius}
          strokeDasharray={circumference}
          strokeDashoffset={offset}
        />
      </svg>
      <div className="score-ring-center">
        <strong>
          {total}
          <small style={{ fontSize: 14, color: "var(--muted)" }}>/{max}</small>
        </strong>
        <span>{percent}%</span>
      </div>
    </div>
  );
}

function GradeDashboard({ grade, role, feedbackInline }) {
  const percent = Math.round((grade.total_score / grade.max_score) * 100);
  const confidencePct = Math.round(grade.confidence * 100);
  const hasQuestionResults = grade.question_results?.length > 0;
  return (
    <section className="result-card">
      <div className="result-heading">
        <div>
          <h2>
            <GraduationCap size={17} /> Grade &amp; feedback
          </h2>
          <p>
            {grade.evaluator} evaluator
            {grade.submission_id ? ` · ${grade.submission_id}` : ""}
          </p>
        </div>
        {grade.needs_faculty_review ? (
          <span className="chip is-warn"><AlertTriangle size={12} /> Faculty review</span>
        ) : (
          <span className="processed-status"><Check size={13} /> Auto-finalized</span>
        )}
      </div>

      <div className="grade-hero">
        <ScoreRing percent={percent} total={grade.total_score} max={grade.max_score} />
        <div className="grade-meta">
          <div>
            <span className="meta-label">Grading confidence</span>
            <div className="confidence-meter">
              <span className="meter"><span style={{ width: `${confidencePct}%` }} /></span>
              <strong>{confidencePct}%</strong>
            </div>
          </div>
          <div>
            <span className="meta-label">
              Test cases · {grade.test_summary.passed}/{grade.test_summary.total} passed
              {grade.test_summary.runner ? ` · ${grade.test_summary.runner} sandbox` : ""}
            </span>
            <div className="test-chips" style={{ marginTop: 6 }}>
              {(grade.test_summary.results || []).map((test) => (
                <span
                  key={test.id}
                  className={`test-chip ${test.passed ? "pass" : "fail"}${test.hidden ? " hidden-test" : ""}`}
                  title={test.error || (test.passed ? "Passed" : `Expected ${test.expected}, got ${test.actual}`)}
                >
                  {test.passed ? <Check size={11} /> : <X size={11} />} {test.id}
                </span>
              ))}
              {!grade.test_summary.total && <span className="chip">No tests for this question</span>}
            </div>
          </div>
          {grade.test_summary.first_failure && (
            <p className="warning-message" style={{ margin: 0 }}>
              First failing test: {grade.test_summary.first_failure}
            </p>
          )}
        </div>
      </div>

      {!feedbackInline && (
        <div className="feedback-block">
          <div className="feedback-card">
            <h3><MessageSquareText size={15} /> Feedback for the student</h3>
            <p>{grade.student_feedback}</p>
          </div>
          {role === "teacher" && grade.teacher_summary && (
          <div className="feedback-card" style={{ marginTop: 12, borderLeftColor: "var(--olive)" }}>
            <h3><BarChart3 size={15} /> Class insight</h3>
            <p>{grade.teacher_summary}</p>
          </div>
          )}
          {grade.weak_topics?.length > 0 && (
          <>
            <h3><Target size={15} /> Practice next</h3>
            <div className="topic-grid">
              {grade.weak_topics.map((item) => (
                <article className="topic-card" key={item.topic}>
                  <strong><BookOpen size={13} /> {item.topic}</strong>
                  <p>{item.suggestion}</p>
                </article>
              ))}
            </div>
          </>
          )}
        </div>
      )}
      {feedbackInline && role === "teacher" && !hasQuestionResults && grade.teacher_summary && (
        <div className="feedback-block">
          <div className="feedback-card" style={{ borderLeftColor: "var(--olive)" }}>
            <h3><BarChart3 size={15} /> Class insight</h3>
            <p>{grade.teacher_summary}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function TeacherStats({ analytics }) {
  if (!analytics) return null;
  return (
    <div className="stats-strip">
      <div className="stat-card"><strong>{analytics.submissions}</strong><span>Submissions</span></div>
      <div className="stat-card"><strong>{analytics.average_percent ?? "—"}{analytics.average_percent != null ? "%" : ""}</strong><span>Average score</span></div>
      <div className="stat-card"><strong>{analytics.pending_review}</strong><span>Awaiting review</span></div>
      <div className="stat-card"><strong>{analytics.faculty_overrides}</strong><span>Faculty decisions</span></div>
    </div>
  );
}

function ReviewQueue({ items, analytics, onDecide }) {
  const [decided, setDecided] = useState({});
  async function decide(item, action) {
    await onDecide(item, action);
    setDecided({ ...decided, [item.id]: action === "accept" ? "Accepted" : "Override recorded" });
  }
  return (
    <section className="result-card">
      <div className="result-heading">
        <div>
          <h2>
            <AlertTriangle size={17} /> Review
          </h2>
        </div>
        <span className="block-count">{items.length} waiting</span>
      </div>
      <TeacherStats analytics={analytics} />
      {items.length === 0 && (
        <div className="empty-result">
          <strong>All clear.</strong>
          <span>No submissions need review.</span>
        </div>
      )}
      <div className="review-list">
        {items.map((item) => (
          <article className="review-item" key={item.id}>
            <div>
              <strong>{item.student}</strong>
              <span>{item.question}</span>
              <span>
                Score {item.score} · Confidence {Math.round(item.confidence * 100)}% · {item.reason}
              </span>
            </div>
            {decided[item.id] ? (
              <span className="processed-status">
                <Check size={14} /> {decided[item.id]}
              </span>
            ) : (
              <div className="review-actions">
                <button className="btn btn-primary" type="button" onClick={() => decide(item, "accept")}>
                  Accept
                </button>
                <button className="btn btn-outline" type="button" onClick={() => decide(item, "override")}>
                  Override
                </button>
              </div>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}

function App() {
  const inputRef = useRef(null);
  const gradeRef = useRef(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [loadingStage, setLoadingStage] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [role, setRole] = useState("student");
  const [grade, setGrade] = useState(null);
  const [reviewQueue, setReviewQueue] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [theme, setTheme] = useState(
    () => document.documentElement.dataset.theme || "light",
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("grading-theme", theme);
    } catch {
      // Storage unavailable (private mode); theme just won't persist.
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#1d1712" : "#f5efe6");
  }, [theme]);

  // While grading runs, walk the stepper through the stages so the wait
  // feels like progress instead of a frozen spinner.
  useEffect(() => {
    if (!isLoading) return undefined;
    setLoadingStage(0);
    const timer = setInterval(
      () => setLoadingStage((stage) => Math.min(stage + 1, PIPELINE_STAGES.length - 1)),
      700,
    );
    return () => clearInterval(timer);
  }, [isLoading]);

  useEffect(() => {
    if (grade && gradeRef.current) {
      gradeRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [grade]);

  async function refreshTeacherData() {
    try {
      const [queueResponse, analyticsResponse] = await Promise.all([
        fetch("/api/review-queue"),
        fetch("/api/analytics"),
      ]);
      if (queueResponse.ok) setReviewQueue(await queueResponse.json());
      if (analyticsResponse.ok) setAnalytics(await analyticsResponse.json());
    } catch {
      // Backend offline; teacher panels simply stay empty.
    }
  }

  async function decideReview(item, action) {
    await fetch(`/api/review-queue/${item.id}/override`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    refreshTeacherData();
  }

  async function processFile(file) {
    if (!file) return;
    setError("");
    setResult(null);
    setGrade(null);
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setError("Please select a PDF file.");
      return;
    }

    setIsLoading(true);
    const form = new FormData();
    form.append("file", file);
    try {
      const response = await fetch("/api/submissions", { method: "POST", body: form });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.detail || "Unable to grade this PDF.");
      }
      setResult(payload.extraction);
      setGrade(payload.grade);
      refreshTeacherData();
    } catch (requestError) {
      setError(
        requestError.message === "Failed to fetch"
          ? "The grading service is unavailable. Start the backend and try again."
          : requestError.message,
      );
    } finally {
      setIsLoading(false);
    }
  }

  function clearFile() {
    setResult(null);
    setGrade(null);
    setError("");
    if (inputRef.current) inputRef.current.value = "";
  }

  const activeStage = isLoading ? loadingStage : grade ? PIPELINE_STAGES.length : result ? 2 : -1;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-content">
          <div className="brand">
            <span className="brand-mark"><GraduationCap size={19} /></span>
            <span>
              <span className="brand-name">Automated Grading</span>
            </span>
          </div>
          <div className="topbar-actions">
            <button
              type="button"
              className="theme-toggle"
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              title={theme === "dark" ? "Light mode" : "Dark mode"}
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <div className="role-switch" role="tablist" aria-label="View as">
            <button
              type="button"
              role="tab"
              aria-selected={role === "student"}
              className={role === "student" ? "is-active" : ""}
              onClick={() => setRole("student")}
            >
              Student
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={role === "teacher"}
              className={role === "teacher" ? "is-active" : ""}
              onClick={() => {
                setRole("teacher");
                refreshTeacherData();
              }}
            >
              Teacher
            </button>
            </div>
          </div>
        </div>
      </header>

      <main className="main-content">
        <section className="hero">
          <section
            className={`upload-card${dragging ? " is-dragging" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              processFile(event.dataTransfer.files[0]);
            }}
          >
            <div className="card-heading">
              <div>
                <h2><Upload size={16} /> Submission</h2>
              </div>
              {grade && (
                <span className="processed-status"><Check size={13} /> Graded</span>
              )}
            </div>

            <button
              className="drop-zone"
              type="button"
              onClick={() => inputRef.current?.click()}
              disabled={isLoading}
            >
              <span className="upload-icon">
                {isLoading ? (
                  <LoaderCircle className="spin" size={20} />
                ) : (
                  <Upload size={20} />
                )}
              </span>
              <span className="drop-title">
                {isLoading ? "Processing…" : "Choose PDF"}
              </span>
              <span className="drop-hint">
                {isLoading
                  ? PIPELINE_STAGES[loadingStage].label + " in progress"
                  : "PDF · 20 MB maximum"}
              </span>
              <input
                ref={inputRef}
                type="file"
                accept="application/pdf,.pdf"
                hidden
                onChange={(event) => processFile(event.target.files?.[0])}
              />
            </button>

            {error && <div className="error-message" role="alert">{error}</div>}

            {result && (
              <div className="file-row">
                <span className="file-icon"><FileText size={17} /></span>
                <span className="file-details">
                  <strong>{result.filename}</strong>
                  <span>{result.page_count} {result.page_count === 1 ? "page" : "pages"}</span>
                </span>
                <button
                  className="remove-file"
                  type="button"
                  aria-label="Remove PDF"
                  onClick={clearFile}
                >
                  <X size={16} />
                </button>
              </div>
            )}

            {result?.warnings?.map((warning) => (
              <p className="warning-message" key={warning}>{warning}</p>
            ))}
          </section>
        </section>

        <SubmissionDetails metadata={result?.submission_metadata} />

        {(isLoading || grade) && <PipelineStepper activeStage={activeStage} />}

        <section className="result-card">
          <div className="result-heading">
            <div>
              <h2><Code2 size={17} /> Code</h2>
              {result && <p>{result.code_blocks.length} block{result.code_blocks.length === 1 ? "" : "s"}</p>}
            </div>
          </div>

          {result ? (
            result.code_blocks.length ? (
              <>
                <div className="code-list">
                  {result.code_blocks.map((block, index) => (
                    <div className="code-question" key={`${index}-${block.code.slice(0, 20)}`}>
                      {block.question_title && (
                        <h3>{block.question_id?.toUpperCase()}: {block.question_title}</h3>
                      )}
                      {block.question_text && (
                        <p className="question-prompt">{block.question_text}</p>
                      )}
                      <article className="code-block">
                        <div className="code-language"><Code2 size={12} /> {block.language}</div>
                        <Editor
                          height={`${Math.min(320, Math.max(90, block.code.split("\n").length * 19 + 24))}px`}
                          language={monacoLanguage(block.language)}
                          theme="beige-dark"
                          value={block.code}
                          options={{
                            readOnly: true,
                            minimap: { enabled: false },
                            scrollBeyondLastLine: false,
                            fontSize: 12.5,
                            fontFamily: "'JetBrains Mono', Consolas, monospace",
                            lineNumbersMinChars: 3,
                            padding: { top: 10, bottom: 10 },
                          }}
                        />
                      </article>
                      <AnalysisChips
                        analysis={
                          grade?.question_results?.[index]?.static_analysis ||
                          (index === 0 ? grade?.static_analysis || result.static_analysis : null)
                        }
                      />
                      <CodeAssessment
                        grade={grade?.question_results?.[index] || (index === 0 ? grade : null)}
                        title={block.question_id ? `${block.question_id.toUpperCase()} assessment` : undefined}
                      />
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <div className="empty-result">
                <strong>No code block was detected.</strong>
                <span>Try a PDF with selectable text. Scanned documents need OCR.</span>
              </div>
            )
          ) : (
            <div className="empty-result">
              <span>No code</span>
            </div>
          )}

        </section>

        <div ref={gradeRef}>
          {grade && (
            <GradeDashboard
              grade={grade}
              role={role}
              feedbackInline={result?.code_blocks?.length > 0}
            />
          )}
        </div>

        {role === "teacher" && (
          <ReviewQueue items={reviewQueue} analytics={analytics} onDecide={decideReview} />
        )}

      </main>
    </div>
  );
}

export default App;
