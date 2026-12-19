import { useEffect, useRef, useState } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import {
  FileText, Plus, Check, X, Trash2, ExternalLink, ShieldCheck, Clock, XCircle,
  Upload, Link as LinkIcon, Loader2,
} from "lucide-react";

const DOC_TYPES = [
  { key: "passport",     label: "Passport" },
  { key: "transcript",   label: "Transcript" },
  { key: "sop",          label: "SOP / Essay" },
  { key: "lor",          label: "Recommendation letter" },
  { key: "financial",    label: "Financial proof" },
  { key: "test_score",   label: "Test score (IELTS/TOEFL/GRE)" },
  { key: "offer_letter", label: "Offer letter" },
  { key: "visa",         label: "Visa document" },
  { key: "other",        label: "Other" },
];

const STATUS_META = {
  pending:  { label: "Pending",  bg: "#FEF3D8", color: "#9A6206", icon: Clock },
  verified: { label: "Verified", bg: "#E2F3E9", color: "#177245", icon: ShieldCheck },
  rejected: { label: "Rejected", bg: "#FDECEA", color: "#B3261E", icon: XCircle },
};

const ACCEPT_STR = ".pdf,.jpg,.jpeg,.png,.webp,.docx,.xlsx,application/pdf,image/jpeg,image/png,image/webp,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const MAX_MB = 25;

function humanBytes(n) {
  if (!n) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}


export default function StudentDocuments({ studentId }) {
  const [docs, setDocs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [tab, setTab] = useState("upload");        // upload | link
  const [saving, setSaving] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);   // 0-100 or null
  const [chosenFile, setChosenFile] = useState(null);
  const [form, setForm] = useState({
    file_name: "", storage_url: "", doc_type: "other", notes: "",
  });
  const fileInputRef = useRef(null);

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get(`/students/${studentId}/documents`);
      setDocs(data.documents || []);
    } catch {
      toast.error("Could not load documents");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [studentId]);

  const resetForm = () => {
    setForm({ file_name: "", storage_url: "", doc_type: "other", notes: "" });
    setChosenFile(null);
    setUploadProgress(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const onFilePicked = (e) => {
    const f = e.target.files?.[0];
    if (!f) { setChosenFile(null); return; }
    if (f.size > MAX_MB * 1024 * 1024) {
      toast.error(`File exceeds ${MAX_MB} MB cap`);
      e.target.value = "";
      return;
    }
    setChosenFile(f);
    if (!form.file_name.trim()) {
      setForm((prev) => ({ ...prev, file_name: f.name }));
    }
  };

  // --- Upload flow: presign → PUT → attach ------------------------

  const uploadAndAttach = async () => {
    if (!chosenFile) {
      toast.error("Choose a file first");
      return;
    }
    if (!form.file_name.trim()) {
      toast.error("Give the document a name");
      return;
    }
    setSaving(true);
    setUploadProgress(0);
    try {
      // 1) Presign
      const { data: pre } = await api.post(
        `/students/${studentId}/documents/presign`,
        {
          file_name: form.file_name.trim(),
          content_type: chosenFile.type || "application/octet-stream",
          size_bytes: chosenFile.size,
        },
      );

      // 2) PUT bytes with progress via XHR (fetch has no upload progress in browsers)
      await new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open(pre.method || "PUT", pre.upload_url);
        Object.entries(pre.headers || {}).forEach(([k, v]) => xhr.setRequestHeader(k, v));
        xhr.upload.onprogress = (evt) => {
          if (evt.lengthComputable) {
            setUploadProgress(Math.round((evt.loaded / evt.total) * 100));
          }
        };
        xhr.onload = () => (xhr.status >= 200 && xhr.status < 300)
          ? resolve()
          : reject(new Error(`Upload failed (HTTP ${xhr.status})`));
        xhr.onerror = () => reject(new Error("Upload failed"));
        xhr.send(chosenFile);
      });

      // 3) Attach to student
      await api.post(`/students/${studentId}/documents`, {
        file_name: form.file_name.trim(),
        object_key: pre.object_key,
        doc_type: form.doc_type,
        notes: form.notes,
        size_bytes: chosenFile.size,
        content_type: chosenFile.type,
      });

      toast.success("Uploaded & attached");
      resetForm();
      setShowForm(false);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || e.message || "Upload failed");
    } finally {
      setSaving(false);
      setUploadProgress(null);
    }
  };

  // --- Paste-URL flow -------------------------------------------

  const attachExternalLink = async () => {
    if (!form.file_name.trim() || !form.storage_url.trim()) {
      toast.error("Name and URL are required");
      return;
    }
    setSaving(true);
    try {
      await api.post(`/students/${studentId}/documents`, {
        file_name: form.file_name.trim(),
        storage_url: form.storage_url.trim(),
        doc_type: form.doc_type,
        notes: form.notes,
      });
      toast.success("Link attached");
      resetForm();
      setShowForm(false);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to attach");
    } finally {
      setSaving(false);
    }
  };

  const verify = async (docId, status) => {
    try {
      await api.put(`/students/${studentId}/documents/${docId}`, { verification_status: status });
      toast.success(`Document ${status}`);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed");
    }
  };

  const remove = async (docId, name) => {
    if (!window.confirm(`Remove "${name}" from this student's document list?`)) return;
    try {
      await api.delete(`/students/${studentId}/documents/${docId}`);
      toast.success("Removed");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed");
    }
  };

  return (
    <div className="bg-white border border-line rounded-md p-7" data-testid="documents-card">
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <FileText className="w-4 h-4 text-brand" strokeWidth={1.5} />
            <div className="label-eyebrow">Documents</div>
          </div>
          <h3 className="font-serif text-2xl">Application dossier</h3>
          <p className="text-xs text-ink-500 mt-1">
            Upload files directly (up to {MAX_MB} MB · PDF/JPG/PNG/WEBP/DOCX/XLSX)
            or paste a cloud link. Signed download links auto-refresh on every click.
          </p>
        </div>
        <button
          onClick={() => { setShowForm((s) => !s); resetForm(); }}
          className="btn-primary text-sm flex items-center gap-1.5 flex-shrink-0"
          data-testid="doc-add-toggle"
        >
          <Plus className="w-3.5 h-3.5" strokeWidth={1.5} />
          {showForm ? "Cancel" : "Add document"}
        </button>
      </div>

      {showForm && (
        <div className="mb-5 p-4 bg-canvas border border-line rounded-md space-y-3" data-testid="doc-form">
          {/* Tab switcher */}
          <div className="flex items-center border-b border-line -mx-4 -mt-4 px-4 mb-2">
            <button
              onClick={() => setTab("upload")}
              data-testid="doc-tab-upload"
              className={`flex items-center gap-1.5 text-sm px-3 py-2.5 border-b-2 transition-colors ${
                tab === "upload"
                  ? "border-brand text-brand"
                  : "border-transparent text-ink-500 hover:text-ink-900"
              }`}
            >
              <Upload className="w-3.5 h-3.5" strokeWidth={1.5} /> Upload file
            </button>
            <button
              onClick={() => setTab("link")}
              data-testid="doc-tab-link"
              className={`flex items-center gap-1.5 text-sm px-3 py-2.5 border-b-2 transition-colors ${
                tab === "link"
                  ? "border-brand text-brand"
                  : "border-transparent text-ink-500 hover:text-ink-900"
              }`}
            >
              <LinkIcon className="w-3.5 h-3.5" strokeWidth={1.5} /> Paste cloud link
            </button>
          </div>

          {tab === "upload" && (
            <div className="space-y-3" data-testid="doc-upload-panel">
              <div>
                <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Choose file</label>
                <div className="mt-1 flex items-center gap-3">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept={ACCEPT_STR}
                    onChange={onFilePicked}
                    data-testid="doc-file-input"
                    className="text-sm file:mr-3 file:py-2 file:px-3 file:rounded-md file:border file:border-line file:bg-white file:text-sm file:font-medium hover:file:bg-canvas"
                  />
                  {chosenFile && (
                    <span className="text-xs text-ink-500" data-testid="doc-file-summary">
                      {chosenFile.name} · {humanBytes(chosenFile.size)}
                    </span>
                  )}
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">File name (as shown)</label>
                  <input
                    value={form.file_name}
                    onChange={(e) => setForm({ ...form, file_name: e.target.value })}
                    placeholder="Passport-scan.pdf"
                    className="input-flat mt-1"
                    data-testid="doc-upload-file-name"
                  />
                </div>
                <div>
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Type</label>
                  <select
                    value={form.doc_type}
                    onChange={(e) => setForm({ ...form, doc_type: e.target.value })}
                    className="input-flat mt-1"
                    data-testid="doc-upload-type"
                  >
                    {DOC_TYPES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Notes (optional)</label>
                  <input
                    value={form.notes}
                    onChange={(e) => setForm({ ...form, notes: e.target.value })}
                    placeholder="Awaiting notarised copy…"
                    className="input-flat mt-1"
                    data-testid="doc-upload-notes"
                  />
                </div>
              </div>
              {uploadProgress !== null && (
                <div className="w-full h-1.5 bg-line rounded-md overflow-hidden" data-testid="doc-upload-progress">
                  <div className="h-full bg-brand transition-all" style={{ width: `${uploadProgress}%` }} />
                </div>
              )}
              <button
                onClick={uploadAndAttach}
                disabled={saving || !chosenFile}
                className="btn-primary text-sm flex items-center gap-1.5 disabled:opacity-60"
                data-testid="doc-upload-submit"
              >
                {saving ? <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Uploading…</> : <><Upload className="w-3.5 h-3.5" /> Upload &amp; attach</>}
              </button>
            </div>
          )}

          {tab === "link" && (
            <div className="space-y-3" data-testid="doc-link-panel">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">File name</label>
                  <input
                    value={form.file_name}
                    onChange={(e) => setForm({ ...form, file_name: e.target.value })}
                    placeholder="Passport-scan.pdf"
                    className="input-flat mt-1"
                    data-testid="doc-file-name"
                  />
                </div>
                <div>
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Type</label>
                  <select
                    value={form.doc_type}
                    onChange={(e) => setForm({ ...form, doc_type: e.target.value })}
                    className="input-flat mt-1"
                    data-testid="doc-type"
                  >
                    {DOC_TYPES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Storage URL</label>
                  <input
                    value={form.storage_url}
                    onChange={(e) => setForm({ ...form, storage_url: e.target.value })}
                    placeholder="https://drive.google.com/…"
                    className="input-flat mt-1"
                    data-testid="doc-storage-url"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Notes (optional)</label>
                  <input
                    value={form.notes}
                    onChange={(e) => setForm({ ...form, notes: e.target.value })}
                    placeholder="Awaiting notarised copy…"
                    className="input-flat mt-1"
                    data-testid="doc-notes"
                  />
                </div>
              </div>
              <button
                onClick={attachExternalLink}
                disabled={saving}
                className="btn-primary text-sm"
                data-testid="doc-save"
              >
                {saving ? "Saving…" : "Attach document"}
              </button>
            </div>
          )}
        </div>
      )}

      {loading ? (
        <div className="text-sm text-ink-500 py-6 text-center">Loading documents…</div>
      ) : docs.length === 0 ? (
        <div
          className="text-sm text-ink-500 py-8 text-center border border-dashed border-line rounded-md"
          data-testid="doc-empty"
        >
          No documents yet. Add the student&apos;s passport, transcripts, and application materials.
        </div>
      ) : (
        <div className="space-y-2" data-testid="doc-list">
          {docs.map((d) => {
            const meta = STATUS_META[d.verification_status] || STATUS_META.pending;
            const Icon = meta.icon;
            const typeLabel = DOC_TYPES.find((t) => t.key === d.doc_type)?.label || d.doc_type;
            return (
              <div
                key={d.id}
                className="p-3 border border-line rounded-md flex items-start gap-3 hover:border-brand/50 transition-colors"
                data-testid={`doc-item-${d.id}`}
              >
                <div
                  className="w-9 h-9 rounded-md flex items-center justify-center flex-shrink-0"
                  style={{ background: meta.bg }}
                >
                  <Icon className="w-4 h-4" strokeWidth={1.5} style={{ color: meta.color }} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <a
                      href={d.storage_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-medium text-sm text-ink-900 hover:text-brand flex items-center gap-1"
                      data-testid={`doc-link-${d.id}`}
                    >
                      {d.file_name}
                      <ExternalLink className="w-3 h-3" strokeWidth={1.5} />
                    </a>
                    <span
                      className="text-[10px] uppercase tracking-[0.12em] px-1.5 py-0.5 rounded-md"
                      style={{ background: meta.bg, color: meta.color }}
                    >
                      {meta.label}
                    </span>
                    {d.storage_backend === "internal" && (
                      <span
                        className="text-[10px] uppercase tracking-[0.12em] px-1.5 py-0.5 rounded-md bg-canvas border border-line text-ink-500"
                        title="Hosted on this platform"
                      >
                        Uploaded
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-ink-500 mt-0.5">
                    {typeLabel} · Uploaded by {d.uploaded_by_name || "—"} · {new Date(d.uploaded_at).toLocaleDateString()}
                    {d.size_bytes ? <> · {humanBytes(d.size_bytes)}</> : null}
                    {d.verified_at && d.verification_status === "verified" && (
                      <> · Verified by {d.verified_by_name} on {new Date(d.verified_at).toLocaleDateString()}</>
                    )}
                  </div>
                  {d.notes && <div className="text-xs text-ink-700 mt-1">{d.notes}</div>}
                </div>
                <div className="flex items-center gap-1 flex-shrink-0">
                  {d.verification_status !== "verified" && (
                    <button
                      onClick={() => verify(d.id, "verified")}
                      className="text-xs text-brand hover:bg-brand/5 rounded-md px-2 py-1 flex items-center gap-1 border border-brand/20"
                      data-testid={`doc-verify-${d.id}`}
                      title="Mark as verified"
                    >
                      <Check className="w-3 h-3" strokeWidth={1.5} /> Verify
                    </button>
                  )}
                  {d.verification_status !== "rejected" && (
                    <button
                      onClick={() => verify(d.id, "rejected")}
                      className="text-xs text-destructive hover:bg-destructive/5 rounded-md px-2 py-1 flex items-center gap-1 border border-destructive/20"
                      data-testid={`doc-reject-${d.id}`}
                      title="Mark as rejected"
                    >
                      <X className="w-3 h-3" strokeWidth={1.5} /> Reject
                    </button>
                  )}
                  <button
                    onClick={() => remove(d.id, d.file_name)}
                    className="text-xs text-ink-500 hover:text-destructive rounded-md p-1"
                    data-testid={`doc-remove-${d.id}`}
                    title="Remove document"
                  >
                    <Trash2 className="w-3.5 h-3.5" strokeWidth={1.5} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
