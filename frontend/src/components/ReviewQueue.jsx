import { useState } from "react";
import { AlertTriangle, Check, ChevronRight, LoaderCircle } from "lucide-react";

function Stats({ analytics }) {
  if (!analytics) return null;
  const avg = analytics.average_percent;
  const items = [
    ["Submissions", analytics.submissions],
    ["Average score", avg != null ? `${avg}%` : "—"],
    ["Awaiting review", analytics.pending_review],
    ["Faculty decisions", analytics.faculty_overrides],
  ];
  return (
    <div className="stats">
      {items.map(([label, value]) => (
        <div className="stat" key={label}><strong>{value}</strong><span>{label}</span></div>
      ))}
    </div>
  );
}

function ReviewItem({ item, onDecide }) {
  const [open, setOpen] = useState(false);
  const [score, setScore] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const max = Number(String(item.score).split("/")[1]) || undefined;
  const confidence = Math.round(item.confidence * 100);

  async function submit(action) {
    setBusy(true);
    await onDecide(item, {
      action,
      corrected_score: action === "override" && score !== "" ? Number(score) : null,
      note,
    });
    setBusy(false);
  }

  const invalid = score === "" || Number(score) < 0 || (max != null && Number(score) > max);

  return (
    <li className={`review-item${open ? " is-open" : ""}`}>
      <button className="review-row" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ChevronRight size={16} className={`chev${open ? " rot" : ""}`} />
        <span className="review-who"><strong>{item.student}</strong><span className="muted">{item.question}</span></span>
        <span className="review-score">{item.score}</span>
        <span className={`badge ${confidence < 50 ? "badge-bad" : "badge-warn"}`}>{confidence}% confident</span>
      </button>
      {open && (
        <div className="review-panel">
          <p className="muted"><AlertTriangle size={13} /> {item.reason}</p>
          <div className="review-form">
            <label>
              Corrected score {max != null && <span className="muted">(0–{max})</span>}
              <input type="number" min="0" max={max} step="0.5" value={score}
                onChange={(e) => setScore(e.target.value)} placeholder="e.g. 7.5" />
            </label>
            <label className="grow">
              Note for the model (optional)
              <textarea rows="2" value={note} onChange={(e) => setNote(e.target.value)}
                placeholder="Why was the AI grade wrong?" />
            </label>
          </div>
          <div className="review-actions">
            <button className="btn btn-primary" type="button" disabled={busy} onClick={() => submit("accept")}>
              {busy ? <LoaderCircle className="spin" size={14} /> : <Check size={14} />} Accept AI grade
            </button>
            <button className="btn btn-outline" type="button" disabled={busy || invalid} onClick={() => submit("override")}>
              Save override
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

export default function ReviewQueue({ items, analytics, loadError, onDecide }) {
  return (
    <section className="stack">
      <Stats analytics={analytics} />
      <div className="card">
        <div className="card-title">
          <h2>Review queue</h2>
          <span className="badge">{items.length} waiting</span>
        </div>
        {loadError ? (
          <div className="empty">
            <strong>Couldn't load the review queue</strong>
            <span>The grading service looks offline. Start the backend, then switch back to Teacher to retry.</span>
          </div>
        ) : items.length === 0 ? (
          <div className="empty"><strong>All clear</strong><span>No submissions need review.</span></div>
        ) : (
          <ul className="review-list">
            {items.map((item) => <ReviewItem key={item.id} item={item} onDecide={onDecide} />)}
          </ul>
        )}
      </div>
    </section>
  );
}
