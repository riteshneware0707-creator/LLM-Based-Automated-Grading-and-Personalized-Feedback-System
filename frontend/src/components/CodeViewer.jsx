import { ChevronDown, ChevronsDownUp, ChevronsUpDown } from "lucide-react";
import { useMemo, useState } from "react";

const LANGUAGE_LABELS = { c: "C", cpp: "C++", "c++": "C++", js: "JavaScript", py: "Python", python: "Python", java: "Java", text: "Plain text" };
const LANGUAGE_OPTIONS = ["python", "java", "c", "cpp", "text"];
const KEYWORDS = /\b(?:and|as|assert|break|case|class|const|continue|def|default|else|elif|extends|for|from|if|import|in|interface|new|null|or|package|pass|private|public|return|static|switch|this|throw|try|void|while|with|yield|true|false|True|False|None)\b/;
const TYPES = /\b(?:bool|boolean|char|double|float|int|long|short|string|String|uint|unsigned|vector|void)\b/;

function tokenise(line) {
  // Keep punctuation as tokens too, so PDF-extracted code remains visually
  // faithful: braces, parentheses, semicolons and operators must not vanish.
  const pattern = /(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|\/\/.*|#.*|\/\*.*?\*\/|\b\w+\b|\d+(?:\.\d+)?|[^\s\w])/g;
  const parts = [];
  let last = 0;
  for (const match of line.matchAll(pattern)) {
    const value = match[0];
    const start = match.index ?? 0;
    if (start > last) parts.push(line.slice(last, start));
    let kind = "plain";
    if (/^(?:\/\/|#|\/\*)/.test(value)) kind = "comment";
    else if (/^[\"']/.test(value)) kind = "string";
    else if (/^\d/.test(value)) kind = "number";
    else if (TYPES.test(value)) kind = "type";
    else if (KEYWORDS.test(value)) kind = "keyword";
    else if (/^[A-Za-z_]\w*$/.test(value) && /^\s*\(/.test(line.slice(start + value.length))) kind = "function";
    else if (/^[A-Za-z_]\w*$/.test(value) && /\s*\./.test(line.slice(start + value.length))) kind = "property";
    else if (/^[{}()[\];,.=:+*/<>!-]$/.test(value)) kind = "punctuation";
    parts.push(<span className={`syntax-${kind}`} key={`${start}-${value}`}>{value}</span>);
    last = start + value.length;
  }
  if (last < line.length) parts.push(line.slice(last));
  return parts.length ? parts : " ";
}

export default function CodeViewer({ code, language }) {
  const detected = String(language || "text").toLowerCase();
  const [displayLanguage, setDisplayLanguage] = useState(detected);
  const [collapsed, setCollapsed] = useState(false);
  const lines = useMemo(() => String(code || "").split("\n"), [code]);
  const label = LANGUAGE_LABELS[displayLanguage] || displayLanguage || "Code";
  return (
    <div className="code-viewer" aria-label={`${label} submission`}>
      <div className="code-viewer-bar">
        <span className="window-dot red" /><span className="window-dot yellow" /><span className="window-dot green" />
        <label className="code-language-select"><select value={displayLanguage} onChange={(event) => setDisplayLanguage(event.target.value)} aria-label="Code language">
          {LANGUAGE_OPTIONS.map((option) => <option key={option} value={option}>{LANGUAGE_LABELS[option]}</option>)}
        </select><ChevronDown size={14} aria-hidden="true" /></label>
        <button type="button" className="code-collapse" onClick={() => setCollapsed((value) => !value)}>
          {collapsed ? <ChevronsDownUp size={14} /> : <ChevronsUpDown size={14} />} {collapsed ? "Expand" : "Collapse"}
        </button>
      </div>
      {!collapsed && <pre className="code-source">{lines.map((line, index) => <span className="code-line" key={`${index}-${line}`}><span className="code-line-number" aria-hidden="true">{index + 1}</span><span className="code-line-content">{tokenise(line)}</span></span>)}</pre>}
      {collapsed && <div className="code-collapsed">{lines.length} lines hidden · click Expand to show code</div>}
    </div>
  );
}
