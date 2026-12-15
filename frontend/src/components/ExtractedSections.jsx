import { useState } from "react";
import { ChevronDown, FileText } from "lucide-react";
import { SECTION_TABS } from "../contracts";

// Collapsed by default: it's debugging context, not the main result.
export default function ExtractedSections({ sections }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState("student_answer");
  if (!sections) return null;
  return (
    <section className="card">
      <button className="collapse-head" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span><FileText size={16} /> Extracted sections <small className="muted">what the grader read from your PDF</small></span>
        <ChevronDown size={18} className={open ? "rot" : ""} />
      </button>
      {open && (
        <div className="collapse-body">
          <div className="tabs" role="tablist">
            {SECTION_TABS.map((t) => (
              <button key={t.id} role="tab" type="button" aria-selected={tab === t.id}
                className={tab === t.id ? "is-active" : ""} onClick={() => setTab(t.id)}>
                {t.label}{!sections[t.id] && <em>missing</em>}
              </button>
            ))}
          </div>
          <pre className="section-body">
            {sections[tab] || `No ${tab.replace("_", " ")} section was detected in this PDF.`}
          </pre>
        </div>
      )}
    </section>
  );
}
