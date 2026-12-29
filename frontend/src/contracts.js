// Shared frontend/backend contracts for the grading pipeline.
// Member B/D/E: keep these shapes in sync with the FastAPI Pydantic models.
// The frontend builds against these shapes now (with mock data) so backend
// integration later is a fetch swap, not a UI rewrite.

export const PIPELINE_STAGES = [
  { id: "ingestion", module: 1, label: "Ingestion", detail: "PDF to text" },
  { id: "extraction", module: 2, label: "Extraction", detail: "Sections + code" },
  { id: "rubric", module: 3, label: "Rubric", detail: "Criteria matched" },
  { id: "static", module: 4, label: "Static analysis", detail: "AST checks" },
  { id: "execution", module: 5, label: "Execution", detail: "Sandboxed tests" },
  { id: "evaluation", module: 6, label: "Automated evaluation", detail: "Rubric grading" },
  { id: "scoring", module: 7, label: "Scoring", detail: "Weighted total" },
  { id: "feedback", module: 9, label: "Feedback", detail: "Student + teacher" },
];

export const SECTION_TABS = [
  { id: "question", label: "Question" },
  { id: "rubric", label: "Rubric" },
  { id: "answer_key", label: "Answer key" },
  { id: "student_answer", label: "Student answer" },
];

// Expected backend endpoints (Member B to confirm):
//   POST /api/extract                    -> ExtractionResult (live today)
//   POST /api/submissions                -> { submission_id, status }
//   GET  /api/submissions/{id}           -> { status, stage, result? }
//   GET  /api/submissions/{id}/grade     -> GradeResult
//   GET  /api/review-queue               -> ReviewItem[]  (low confidence)
//   POST /api/review-queue/{id}/override -> { ok }        (faculty correction)
//
// GradeResult shape the dashboard renders:
// {
//   total_score: number, max_score: number, confidence: number (0..1),
//   needs_faculty_review: boolean,
//   criterion_evaluations: [{ criterion_id, description, marks_awarded,
//                             max_marks, justification, errors: [] }],
//   test_summary: { passed, total, first_failure },
//   student_feedback: string, teacher_summary: string,
//   weak_topics: [{ topic, suggestion }],
// }
