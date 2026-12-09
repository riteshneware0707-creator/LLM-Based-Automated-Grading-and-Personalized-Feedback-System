// Mock pipeline output so Member A can build dashboards before Modules 3-10
// exist. Shapes match contracts.js; replace with real API responses later.

export const mockGradeResult = {
  total_score: 7,
  max_score: 10,
  confidence: 0.82,
  needs_faculty_review: false,
  criterion_evaluations: [
    {
      criterion_id: "correctness",
      description: "Correctness",
      marks_awarded: 3,
      max_marks: 5,
      justification:
        "Handles the common case but fails when the input list is empty.",
      errors: ["Missing empty-input guard before indexing items[0]"],
    },
    {
      criterion_id: "logic",
      description: "Logic & structure",
      marks_awarded: 2,
      max_marks: 3,
      justification: "Loop and accumulator are correct; one redundant pass.",
      errors: [],
    },
    {
      criterion_id: "style",
      description: "Code quality",
      marks_awarded: 2,
      max_marks: 2,
      justification: "Clear naming and consistent indentation.",
      errors: [],
    },
  ],
  test_summary: {
    passed: 4,
    total: 5,
    first_failure: "test_empty_input: IndexError on empty list",
  },
  student_feedback:
    "Good structure overall — your loop and accumulator logic are right. The one thing costing you marks is the empty-list case: your code reads items[0] before checking the list has anything in it. Add a guard at the top and you would pass all five tests.",
  teacher_summary:
    "Class trend: 6 of 18 submissions missed the empty-input edge case. Consider a short recap on defensive input checks before the next lab.",
  weak_topics: [
    { topic: "Edge-case handling", suggestion: "Practice: guard clauses and boundary inputs" },
    { topic: "List indexing safety", suggestion: "Practice: safe first/last element access" },
  ],
};

export const mockReviewQueue = [
  {
    id: "sub-1042",
    student: "Student 1042",
    question: "Q3 — Calculate total with discount",
    score: "6 / 10",
    confidence: 0.54,
    reason: "LLM score and test pass-rate disagree",
  },
  {
    id: "sub-1057",
    student: "Student 1057",
    question: "Q3 — Calculate total with discount",
    score: "4 / 10",
    confidence: 0.47,
    reason: "Syntax error, partial credit uncertain",
  },
  {
    id: "sub-1061",
    student: "Student 1061",
    question: "Q5 — Recursive factorial",
    score: "8 / 10",
    confidence: 0.61,
    reason: "Borderline between rubric bands",
  },
];
