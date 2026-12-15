export default function SubmissionDetails({ metadata }) {
  if (!metadata) return null;
  const details = [
    ["Student", metadata.student_name],
    ["Registration", metadata.registration_number],
    ["Submitted", metadata.submission_date],
    ["Marks in PDF", metadata.document_total_marks],
    ...(metadata.question_marks || []).map((q) => [`${q.question} · PDF marks`, `${q.awarded}/${q.maximum}`]),
  ].filter(([, v]) => v);
  if (!details.length) return null;
  return (
    <dl className="card details">
      {details.map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}
