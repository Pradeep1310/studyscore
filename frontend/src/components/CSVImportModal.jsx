import { useState, useRef } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import { Upload, X, AlertTriangle, CheckCircle2, FileText } from "lucide-react";

/**
 * Reusable CSV import modal for the 3 Destination Intelligence collections.
 * Props:
 *   open: boolean
 *   onClose: () => void
 *   onImported: () => void
 *   title: string                    e.g. "Import destinations from CSV"
 *   endpoint: string                 e.g. "/admin/destinations/import"
 *   templateHeader: string           comma-separated CSV header to show as the template
 *   templateExampleRow: string       a single example data row
 *   collectionLabel: string          singular noun for messages: "destination" / "rule" / "shortlist entry"
 *   testIdPrefix: string             prefix for data-testid attributes
 */
export default function CSVImportModal({
  open, onClose, onImported,
  title, endpoint, templateHeader, templateExampleRow, collectionLabel, testIdPrefix,
}) {
  const [csvText, setCsvText] = useState("");
  const [preview, setPreview] = useState(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const fileRef = useRef(null);

  if (!open) return null;

  const reset = () => {
    setCsvText("");
    setPreview(null);
    setImportResult(null);
    if (fileRef.current) fileRef.current.value = "";
  };

  const close = () => { reset(); onClose(); };

  const handleFile = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    if (!/\.csv$/i.test(f.name)) {
      toast.error("Only .csv files are supported");
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = String(ev.target?.result || "");
      setCsvText(text);
      setPreview(null);
      setImportResult(null);
    };
    reader.readAsText(f);
  };

  const previewParse = async () => {
    if (!csvText.trim()) {
      toast.error("Paste CSV text or choose a file first");
      return;
    }
    setLoadingPreview(true);
    setImportResult(null);
    try {
      const { data } = await api.post(endpoint, { csv_text: csvText, execute: false });
      setPreview(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not parse CSV");
    } finally { setLoadingPreview(false); }
  };

  const confirmImport = async () => {
    setImporting(true);
    try {
      const { data } = await api.post(endpoint, { csv_text: csvText, execute: true });
      setImportResult(data);
      toast.success(`${data.created} ${collectionLabel}${data.created === 1 ? "" : "s"} imported${data.skipped.length ? `, ${data.skipped.length} skipped` : ""}`);
      onImported();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Import failed");
    } finally { setImporting(false); }
  };

  const previewColumns = preview && preview.preview.length > 0 ? Object.keys(preview.preview[0]) : [];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4 overflow-auto"
      data-testid={`${testIdPrefix}-modal`}
    >
      <div className="bg-white border border-line rounded-md w-full max-w-3xl my-8 max-h-[90vh] overflow-auto">
        <div className="px-6 py-4 border-b border-line flex items-center justify-between sticky top-0 bg-white z-10">
          <div className="flex items-center gap-2">
            <FileText className="w-5 h-5 text-brand" strokeWidth={1.5} />
            <h3 className="font-serif text-2xl">{title}</h3>
          </div>
          <button onClick={close} className="text-ink-500 hover:text-ink-900" data-testid={`${testIdPrefix}-close`}>
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          {/* CSV input */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="text-xs uppercase tracking-wide text-ink-500 font-semibold">CSV input</label>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  className="text-sm text-brand hover:underline flex items-center gap-1"
                  data-testid={`${testIdPrefix}-file-btn`}
                >
                  <Upload className="w-3.5 h-3.5" /> Choose .csv file
                </button>
                <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={handleFile} className="hidden" />
              </div>
            </div>
            <textarea
              value={csvText}
              onChange={(e) => { setCsvText(e.target.value); setPreview(null); setImportResult(null); }}
              rows={6}
              className="input-flat font-mono text-xs"
              placeholder={`${templateHeader}\n${templateExampleRow}`}
              data-testid={`${testIdPrefix}-textarea`}
            />
            <div className="text-[11px] text-ink-500 mt-2 leading-relaxed">
              <div className="font-semibold text-ink-700">Expected header (first line):</div>
              <code className="block bg-surface-alt/60 p-1.5 rounded-md font-mono text-[10px] overflow-x-auto">{templateHeader}</code>
              <div className="mt-1">
                Empty cells stay empty. Type literal <code className="font-mono bg-surface-alt/60 px-1">[VERIFY]</code> wherever you want to mark
                a field that still needs human review — it imports as that text, never auto-filled.
              </div>
            </div>
          </div>

          {/* Step 1: parse preview */}
          {!preview && !importResult && (
            <div className="flex justify-end gap-2">
              <button onClick={close} className="btn-secondary">Cancel</button>
              <button
                onClick={previewParse}
                disabled={loadingPreview || !csvText.trim()}
                className="btn-primary"
                data-testid={`${testIdPrefix}-preview-btn`}
              >
                {loadingPreview ? "Parsing…" : "Parse & preview"}
              </button>
            </div>
          )}

          {/* Step 2: preview + confirm */}
          {preview && !importResult && (
            <>
              <div className="border border-line rounded-md p-4 bg-canvas/40" data-testid={`${testIdPrefix}-preview`}>
                <div className="text-[11px] uppercase tracking-wide text-ink-500 mb-2">
                  Preview · first {preview.preview.length} of {preview.total_rows} valid row{preview.total_rows === 1 ? "" : "s"}
                </div>
                {preview.preview.length === 0 ? (
                  <p className="text-sm text-destructive">No valid rows parsed. Check your CSV header and required columns.</p>
                ) : (
                  <div className="overflow-x-auto -mx-4">
                    <table className="text-xs w-full">
                      <thead>
                        <tr className="bg-surface-alt/60 text-left">
                          {previewColumns.map((c) => (
                            <th key={c} className="px-3 py-2 font-semibold">{c}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {preview.preview.map((r, i) => (
                          <tr key={i} className="border-t border-line">
                            {previewColumns.map((c) => (
                              <td key={c} className="px-3 py-2 align-top max-w-[180px] truncate" title={String(r[c])}>
                                {Array.isArray(r[c]) ? r[c].join(", ") :
                                  (r[c] === null || r[c] === undefined || r[c] === "")
                                    ? <span className="text-ink-500">—</span>
                                    : String(r[c])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {preview.would_skip.length > 0 && (
                <div className="border border-destructive/30 bg-destructive/5 rounded-md p-4" data-testid={`${testIdPrefix}-skipped`}>
                  <div className="flex items-center gap-2 mb-2">
                    <AlertTriangle className="w-4 h-4 text-destructive" />
                    <div className="text-sm font-semibold text-destructive">
                      {preview.would_skip.length} row{preview.would_skip.length === 1 ? "" : "s"} will be skipped
                    </div>
                  </div>
                  <ul className="text-xs space-y-1 max-h-40 overflow-auto">
                    {preview.would_skip.map((s, i) => (
                      <li key={i}><span className="font-mono">Row {s.row}:</span> {s.reason}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="flex justify-end gap-2">
                <button onClick={() => setPreview(null)} className="btn-secondary">Back / edit CSV</button>
                <button
                  onClick={confirmImport}
                  disabled={importing || preview.total_rows === 0}
                  className="btn-primary"
                  data-testid={`${testIdPrefix}-confirm-btn`}
                >
                  {importing ? "Importing…" : `Confirm import (${preview.total_rows})`}
                </button>
              </div>
            </>
          )}

          {/* Step 3: result */}
          {importResult && (
            <>
              <div className="border border-line rounded-md p-5 bg-canvas/40" data-testid={`${testIdPrefix}-result`}>
                <div className="flex items-center gap-2 mb-2">
                  <CheckCircle2 className="w-5 h-5 text-brand" />
                  <div className="font-serif text-xl">
                    {importResult.created} {collectionLabel}{importResult.created === 1 ? "" : "s"} imported
                  </div>
                </div>
                {importResult.skipped.length > 0 && (
                  <>
                    <div className="text-xs text-destructive mt-3 font-semibold">{importResult.skipped.length} skipped:</div>
                    <ul className="text-xs space-y-1 mt-1 max-h-40 overflow-auto">
                      {importResult.skipped.map((s, i) => (
                        <li key={i}><span className="font-mono">Row {s.row}:</span> {s.reason}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
              <div className="flex justify-end">
                <button onClick={close} className="btn-primary" data-testid={`${testIdPrefix}-done`}>Done</button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
