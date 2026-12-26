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

// ---- Batch evaluation (faculty ZIP -> dashboard) ----
// Regno format in the user's college: 25BCE2341 = year(2) + branch(3) + number(4).
export const REGNO_PATTERN = /^\d{2}[A-Z]{3}\d{4}$/;

export const sampleProblem = {
  id: "Q1",
  title: "Calculate total with discount",
  description:
    "Write total_price(items, discount) that totals the item prices and applies the discount. Handle an empty list safely.",
  requiredFunctions: ["total_price"],
  whitelistTerms: ["for", "return"],
  bannedTerms: ["eval", "exec", "import os"],
  testCases: [
    { id: "test_basic", description: "Normal list with a 10% discount", input: "[100, 250, 50], 0.1", expected: "360", hidden: false },
    { id: "test_single", description: "Single item, no discount", input: "[499], 0", expected: "499", hidden: false },
    { id: "test_no_discount", description: "Multiple items, discount omitted", input: "[10, 20, 30]", expected: "60", hidden: false },
    { id: "test_empty_input", description: "Empty list must not crash (edge case)", input: "[], 0.1", expected: "0", hidden: true },
    { id: "test_full_discount", description: "100% discount returns zero", input: "[200, 300], 1", expected: "0", hidden: true },
  ],
};

// The rubric: criteria + fixed mark distribution, weighted by correctness (total = 10).
// This is the rubric the LLM grades against and the teacher reviews against.
export const rubricCriteria = [
  { key: "correctness", label: "Correctness (test cases passed)", max: 6, basis: "6 × tests passed / total tests" },
  { key: "syntax", label: "Correct syntax", max: 1.5, basis: "Full marks only if the code parses and runs" },
  { key: "functions", label: "Required functions used", max: 1.5, basis: "1.5 × required functions found / required" },
  { key: "whitelist", label: "Whitelist terms used, no banned terms", max: 1, basis: "Whitelist terms present and no banned term" },
];

export const markDistribution = rubricCriteria;

function marksFor(c) {
  const total =
    6 * (c.testsPassed / c.testsTotal) +
    (c.syntaxOk ? 1.5 : 0) +
    1.5 * (c.functionsUsed / c.functionsRequired) +
    (c.whitelistOk ? 1 : 0);
  return Math.round(total * 2) / 2;
}

const batchSeed = [
  { regno: "25BCE2341", name: "Aayush", status: "LLM graded",
    correctness: { testsPassed: 4, testsTotal: 5, syntaxOk: true, functionsUsed: 1, functionsRequired: 1, whitelistOk: true },
    feedback: "Good loop logic. Missing the empty-list guard, so test_empty_input fails.",
    reviewComment: "", tokens: { input: 1840, output: 420 } },
  { regno: "25BCE2342", name: "Student 2342", status: "LLM graded",
    correctness: { testsPassed: 5, testsTotal: 5, syntaxOk: true, functionsUsed: 1, functionsRequired: 1, whitelistOk: true },
    feedback: "All tests pass, clean structure, required function and whitelist terms used correctly.",
    reviewComment: "", tokens: { input: 1715, output: 380 } },
  { regno: "25BCE2343", name: "Student 2343", status: "Needs review",
    correctness: { testsPassed: 2, testsTotal: 5, syntaxOk: true, functionsUsed: 1, functionsRequired: 1, whitelistOk: false },
    feedback: "Discount applied before totalling and a banned term (eval) was used. Only basic cases pass.",
    reviewComment: "", tokens: { input: 1990, output: 510 } },
  { regno: "25BCE2344", name: "Student 2344", status: "Needs review",
    correctness: { testsPassed: 0, testsTotal: 5, syntaxOk: false, functionsUsed: 0, functionsRequired: 1, whitelistOk: true },
    feedback: "Syntax error on line 3 and total_price is not defined, so no test could run.",
    reviewComment: "", tokens: { input: 1620, output: 455 } },
  { regno: "25BCE2345", name: "Student 2345", status: "LLM graded", failedTests: ["test_full_discount"],
    correctness: { testsPassed: 4, testsTotal: 5, syntaxOk: true, functionsUsed: 1, functionsRequired: 1, whitelistOk: true },
    feedback: "Almost there. The 100% discount case returns the full total instead of zero.",
    reviewComment: "", tokens: { input: 1785, output: 405 } },
  { regno: "25BCE2346", name: "Student 2346", status: "Teacher marked", failedTests: [],
    correctness: { testsPassed: 5, testsTotal: 5, syntaxOk: true, functionsUsed: 1, functionsRequired: 1, whitelistOk: true },
    feedback: "All tests pass. Rounding to a whole number could hide small errors on other inputs.",
    reviewComment: "Verified manually in lab. 1 mark deducted for the rounding approach.", teacherMarks: 9,
    tokens: { input: 1810, output: 398 } },
];

export const sampleBatchStudents = batchSeed.map((s) => ({
  ...s,
  maxMarks: 10,
  llmMarks: marksFor(s.correctness),
  teacherMarks: s.teacherMarks ?? null,
  testResults: sampleProblem.testCases.map((t, i) => ({
    id: t.id,
    passed: s.failedTests ? !s.failedTests.includes(t.id)
      : s.correctness.testsPassed === 4 ? t.id !== "test_empty_input"
      : i < s.correctness.testsPassed,
  })),
}));

// Each student's submitted work, so the teacher can open and inspect it
// individually from the batch dashboard.
const codeByRegno = {
  "25BCE2341": `def total_price(items, discount=0):
    total = items[0]
    for price in items[1:]:
        total += price
    return total * (1 - discount)`,
  "25BCE2342": `def total_price(items, discount=0):
    if not items:
        return 0
    total = 0
    for price in items:
        total += price
    return total * (1 - discount)`,
  "25BCE2343": `def total_price(items, discount=0):
    total = eval("+".join(str(p) for p in items))
    return total - discount`,
  "25BCE2344": `def total(items, discount=0)
    total = 0
    for price in items
        total += price
    return total`,
  "25BCE2345": `def total_price(items, discount=0):
    total = 0
    for price in items:
        total += price
    if discount == 1:
        return total
    return total * (1 - discount)`,
  "25BCE2346": `def total_price(items, discount=0):
    if len(items) == 0:
        return 0
    total = 0
    for price in items:
        total = total + price
    return round(total * (1 - discount))`,
};
sampleBatchStudents.forEach((s) => {
  s.submission = {
    fileName: `${s.regno}.pdf`,
    language: "Python",
    code: codeByRegno[s.regno] || "",
  };
});
