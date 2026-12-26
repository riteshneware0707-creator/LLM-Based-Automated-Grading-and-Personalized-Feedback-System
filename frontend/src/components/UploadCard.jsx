import { useRef, useState } from "react";
import { Check, FileText, LoaderCircle, RotateCcw, Upload, X } from "lucide-react";

function formatSize(bytes) {
  if (!bytes) return "";
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export default function UploadCard({ isLoading, stageLabel, error, result, graded, selectedFile, onFile, onClear }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const compact = Boolean(result);

  function handleDrop(event) {
    event.preventDefault();
    setDragging(false);
    if (!isLoading) onFile(event.dataTransfer.files[0]);
  }

  return (
    <section
      className={`card upload-card${dragging ? " is-dragging" : ""}${compact ? " is-compact" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false); }}
      onDrop={handleDrop}
    >
      {!compact && (
        <button className="drop-zone" type="button" disabled={isLoading} onClick={() => inputRef.current?.click()}>
          <span className="upload-icon">
            {isLoading ? <LoaderCircle className="spin" size={26} /> : <Upload size={26} />}
          </span>
          <span className="drop-title">{isLoading ? "Grading your submission…" : "Drop your PDF here"}</span>
          <span className="drop-hint">
            {isLoading ? stageLabel : "or click to browse · PDF up to 20 MB"}
          </span>
          {selectedFile && (
            <span className="selected-file" title={selectedFile.name}>
              <FileText size={14} /> {selectedFile.name}
              {selectedFile.size ? ` · ${formatSize(selectedFile.size)}` : ""}
            </span>
          )}
        </button>
      )}

      {!compact && !isLoading && (
        <div className="upload-meta" aria-label="Supported submissions">
          <span>Python</span><span>C</span><span>C++</span><span>Java</span>
          <small>Use a PDF with selectable text — scanned pages need OCR.</small>
        </div>
      )}

      {compact && (
        <div className="file-row">
          <span className="file-icon"><FileText size={18} /></span>
          <span className="file-details">
            <strong title={result.filename}>{result.filename}</strong>
            <span>{result.page_count} {result.page_count === 1 ? "page" : "pages"}</span>
          </span>
          {graded && <span className="badge badge-good"><Check size={12} /> Graded</span>}
          <button className="icon-btn" type="button" aria-label="Remove PDF" onClick={onClear}>
            <X size={16} />
          </button>
        </div>
      )}

      {compact && (
        <button className="btn btn-outline btn-block" type="button" disabled={isLoading}
          onClick={() => inputRef.current?.click()}>
          <RotateCcw size={14} /> Grade another PDF
        </button>
      )}

      <input ref={inputRef} type="file" accept="application/pdf,.pdf" hidden
        onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {result?.warnings?.map((w) => <div className="alert alert-warn" key={w}>{w}</div>)}
    </section>
  );
}
