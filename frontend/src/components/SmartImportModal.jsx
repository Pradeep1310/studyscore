import { useEffect, useRef, useState } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import { Upload, X } from "lucide-react";

/**
 * Smart student import: upload the agent's own .xlsx/.csv file or paste
 * from Excel/Google Sheets, confirm the auto-detected column mapping,
 * preview duplicates/errors, then import. No exact headers required.
 */
export default function SmartImportModal({ open, onClose, onImported }) {
  const [step, setStep] = useState("input"); // input | mapping
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(null); // {headers, rows, mapping, fields, validation}
  const [mapping, setMapping] = useState([]);
  const [validation, setValidation] = useState(null);
  const [team, setTeam] = useState([]);
  const [defaultAssignee, setDefaultAssignee] = useState("routing");
  const fileRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    api.get("/team/users")
      .then(({ data }) => setTeam(Array.isArray(data) ? data : []))
      .catch(() => setTeam([]));
  }, [open]);

  if (!open) return null;

  const reset = () => {
    setStep("input"); setText(""); setPreview(null);
    setMapping([]); setValidation(null); setDefaultAssignee("routing");
  };
  const close = () => { reset(); onClose(); };

  const showPreview = (data) => {
    setPreview(data);
    setMapping(data.mapping);
    setValidation(data.validation);
    setStep("mapping");
  };

  const previewPaste = async () => {
    if (!text.trim()) { toast.error("Paste your sheet first, including the header row."); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/students/import/preview", { text });
      showPreview(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not read that sheet");
    } finally { setBusy(false); }
  };

  const previewFile = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const { data } = await api.post("/students/import/preview-file", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      showPreview(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not read that file");
    } finally { setBusy(false); }
  };

  const changeMapping = async (idx, field) => {
    const next = mapping.map((m, i) => (i === idx ? (field || null) : m));
    setMapping(next);
    try {
      const { data } = await api.post("/students/import/validate", {
        headers: preview.headers, rows: preview.rows, mapping: next,
      });
      setValidation(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not re-check the mapping");
    }
  };

  const commit = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/students/import/commit", {
        headers: preview.headers, rows: preview.rows, mapping,
        default_assigned_to: defaultAssignee,
      });
      toast.success(
        `Imported ${data.created} students` +
        (data.duplicates ? ` · ${data.duplicates} duplicates skipped` : "") +
        (data.errors.length ? ` · ${data.errors.length} rows skipped` : ""));
      onImported();
      close();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Import failed");
    } finally { setBusy(false); }
  };

  const nameMapped = mapping.includes("full_name") || mapping.includes("first_name");
  const ready = validation?.ready ?? 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid="import-modal">
      <div className="bg-white border border-line rounded-md w-full max-w-3xl p-7 max-h-[92vh] overflow-y-auto">
        <div className="flex items-center justify-between mb-2">
          <h3 className="font-serif text-2xl">Import students</h3>
          <button onClick={close} className="text-ink-500 hover:text-ink-900"><X className="w-5 h-5" /></button>
        </div>

        {step === "input" && (
          <>
            <p className="text-sm text-ink-700 mb-4">
              Use your own sheet as it is — Excel or Google Sheets, your
              headers, your column order. We detect the columns and you
              confirm before anything is imported.
            </p>
            <button
              onClick={() => fileRef.current?.click()} disabled={busy}
              data-testid="import-upload-btn"
              className="w-full border border-dashed border-line rounded-md py-6 text-sm font-medium hover:border-brand hover:bg-brand/5 flex items-center justify-center gap-2 disabled:opacity-50 mb-4"
            >
              <Upload className="w-4 h-4" /> Upload .xlsx or .csv file
            </button>
            <input
              ref={fileRef} type="file" accept=".xlsx,.csv,.tsv,.txt"
              className="hidden" data-testid="import-file-input"
              onChange={(e) => previewFile(e.target.files?.[0])}
            />
            <div className="text-xs text-ink-500 uppercase tracking-wide mb-2">
              Or paste from Excel / Google Sheets (include the header row)
            </div>
            <textarea
              data-testid="import-paste-text" value={text}
              onChange={(e) => setText(e.target.value)} rows={8}
              className="input-flat font-mono text-xs"
              placeholder={"Student Name\tMobile No.\tDestination\tCounsellor\nAarav Mehta\t9876543210\tUnited Kingdom\tPriya"}
            />
            <div className="flex justify-end gap-2 mt-4">
              <button onClick={close} className="btn-secondary">Cancel</button>
              <button onClick={previewPaste} disabled={busy} className="btn-primary" data-testid="import-preview-btn">
                {busy ? "Reading…" : "Preview columns"}
              </button>
            </div>
          </>
        )}

        {step === "mapping" && preview && (
          <>
            <p className="text-sm text-ink-700 mb-4">
              We matched your columns below. Change any dropdown that looks
              wrong, or set it to Ignore. Nothing is imported yet.
            </p>
            <div className="overflow-x-auto border border-line rounded-md mb-4">
              <table className="w-full text-sm" data-testid="import-mapping-table">
                <thead>
                  <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                    <th className="px-4 py-3 font-semibold">Your column</th>
                    <th className="px-4 py-3 font-semibold">Import as</th>
                    <th className="px-4 py-3 font-semibold">Example</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.headers.map((h, idx) => (
                    <tr key={idx} className="border-t border-line">
                      <td className="px-4 py-2.5 font-medium">{h}</td>
                      <td className="px-4 py-2.5">
                        <select
                          value={mapping[idx] || ""} data-testid={`import-map-${idx}`}
                          onChange={(e) => changeMapping(idx, e.target.value)}
                          className="input-flat py-1.5"
                        >
                          <option value="">Ignore this column</option>
                          {preview.fields.map((f) => (
                            <option key={f.key} value={f.key}>{f.label}</option>
                          ))}
                        </select>
                      </td>
                      <td className="px-4 py-2.5 text-ink-500 truncate max-w-[180px]">
                        {preview.rows.find((r) => r[idx])?.[idx] || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {validation && (
              <div className="text-sm mb-4" data-testid="import-validation">
                <span className="font-medium">{validation.ready} ready</span>
                {" · "}{validation.duplicates} duplicates skipped
                {" · "}{validation.errors} rows with errors
                {validation.over_cap > 0 && (
                  <span className="text-[#B3261E]">
                    {" · "}{validation.over_cap} over your plan limit
                    ({validation.remaining} spots left)
                  </span>
                )}
                {validation.counsellor_unmatched > 0 && (
                  <div className="text-ink-500 mt-1">
                    {validation.counsellor_unmatched} counsellor name(s) in
                    the sheet match nobody on your team — those students use
                    the default below.
                  </div>
                )}
                {validation.problems.length > 0 && (
                  <ul className="text-ink-500 mt-2 list-disc pl-5">
                    {validation.problems.slice(0, 5).map((p, i) => <li key={i}>{p}</li>)}
                  </ul>
                )}
              </div>
            )}

            <div className="mb-5">
              <label className="text-sm font-medium">If a row has no counsellor</label>
              <select
                value={defaultAssignee} data-testid="import-default-assignee"
                onChange={(e) => setDefaultAssignee(e.target.value)}
                className="input-flat mt-1"
              >
                <option value="routing">Auto-route to a counsellor</option>
                <option value="unassigned">Leave unassigned</option>
                {team.filter((u) => u.is_active !== false).map((u) => (
                  <option key={u.id} value={u.id}>Assign to {u.full_name}</option>
                ))}
              </select>
            </div>

            {!nameMapped && (
              <p className="text-sm text-[#B3261E] mb-3">
                Map Student name (or First name) to continue.
              </p>
            )}
            <div className="flex justify-between gap-2">
              <button onClick={() => setStep("input")} className="btn-secondary">Back</button>
              <div className="flex gap-2">
                <button onClick={close} className="btn-secondary">Cancel</button>
                <button
                  onClick={commit} disabled={busy || !nameMapped || ready === 0}
                  className="btn-primary disabled:opacity-50" data-testid="import-commit-btn"
                >
                  {busy ? "Importing…" : `Import ${ready} students`}
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
