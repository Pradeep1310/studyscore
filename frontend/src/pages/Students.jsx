import { useEffect, useState, useMemo } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { useAuth } from "../lib/auth";
import { toast } from "sonner";
import { Plus, Search, Sparkles, X } from "lucide-react";

const SEG = {
  hot:  { label: "Hot",  bg: "#FDECEA", text: "#B3261E" },
  warm: { label: "Warm", bg: "#FEF3D8", text: "#9A6206" },
  cold: { label: "Cold", bg: "#EAF0FF", text: "#2449D6" },
  lost: { label: "Lost", bg: "#E3E9F2", text: "#34465E" },
};

const STAGES = ["inquiry", "shortlisting", "applying", "offer", "visa", "enrolled"];

function NewStudentModal({ open, onClose, onCreated }) {
  const [form, setForm] = useState({
    full_name: "", email: "", phone: "", country_interest: "", course_interest: "",
    budget_usd: 25000, segment: "warm", stage: "inquiry", notes: "", date_of_birth: "",
  });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  if (!open) return null;
  const submit = async (e) => {
    e.preventDefault();
    try {
      const { data } = await api.post("/students", { ...form, budget_usd: Number(form.budget_usd) || null, date_of_birth: form.date_of_birth || null, });
      toast.success(`${data.full_name} added`);
      onCreated(data); onClose();
    } catch (err) {
      // Duplicate email/phone → backend returns 409 with a rich detail payload:
      //   { detail: { code: "duplicate_student", message: "...", existing: {...} } }
      // Surface the friendly message; fall back to a generic string otherwise.
      const detail = err?.response?.data?.detail;
      let msg = "Failed to create";
      if (typeof detail === "string") msg = detail;
      else if (detail && typeof detail === "object") {
        if (detail.code === "duplicate_student" && detail.existing) {
          msg = `Already on file as ${detail.existing.full_name}. Open their record instead.`;
        } else if (detail.message) {
          msg = detail.message;
        }
      }
      toast.error(msg);
    }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid="new-student-modal">
      <form onSubmit={submit} className="bg-white border border-line rounded-md w-full max-w-lg p-7">
        <div className="flex items-center justify-between mb-5">
          <h3 className="font-serif text-2xl">New student</h3>
          <button type="button" onClick={onClose} className="text-ink-500 hover:text-ink-900"><X className="w-5 h-5" /></button>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2"><label className="text-sm font-medium">Full name</label><input className="input-flat mt-1" required value={form.full_name} onChange={set("full_name")} data-testid="ns-name" /></div>
          <div><label className="text-sm font-medium">Email</label><input type="email" className="input-flat mt-1" value={form.email} onChange={set("email")} /></div>
          <div><label className="text-sm font-medium">Phone</label><input className="input-flat mt-1" value={form.phone} onChange={set("phone")} /></div>
          <div><label className="text-sm font-medium">Country interest</label><input className="input-flat mt-1" value={form.country_interest} onChange={set("country_interest")} /></div>
          <div><label className="text-sm font-medium">Course interest</label><input className="input-flat mt-1" value={form.course_interest} onChange={set("course_interest")} /></div>
          <div><label className="text-sm font-medium">Budget (USD/yr)</label><input type="number" className="input-flat mt-1" value={form.budget_usd} onChange={set("budget_usd")} /></div>
          <div><label className="text-sm font-medium">Date of birth</label><input type="date" className="input-flat mt-1" value={form.date_of_birth} onChange={set("date_of_birth")} data-testid="ns-dob" /><p className="text-xs text-ink-500 mt-1">Optional. If under 18, this student is automatically excluded from any ad targeting.</p></div>
          <div>
            <label className="text-sm font-medium">Segment</label>
            <select className="input-flat mt-1" value={form.segment} onChange={set("segment")}>
              {Object.keys(SEG).map((s) => <option key={s} value={s}>{SEG[s].label}</option>)}
            </select>
          </div>
          <div className="col-span-2">
            <label className="text-sm font-medium">Stage</label>
            <select className="input-flat mt-1" value={form.stage} onChange={set("stage")}>
              {STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div className="col-span-2"><label className="text-sm font-medium">Notes</label><textarea className="input-flat mt-1" rows={3} value={form.notes} onChange={set("notes")} /></div>
        </div>
        <div className="flex justify-end gap-2 mt-6">
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" className="btn-primary" data-testid="ns-submit">Add student</button>
        </div>
      </form>
    </div>
  );
}

export default function Students() {
  const [params, setParams] = useSearchParams();
  const { user } = useAuth();
  const isOwner = user?.role === "agency_owner";
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [segment, setSegment] = useState(params.get("segment") || "");
  const [assigned, setAssigned] = useState(params.get("assigned") || "");
  const [modal, setModal] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [csvText, setCsvText] = useState("");
  const nav = useNavigate();

  const fetchList = async () => {
    setLoading(true);
    const q = {}; if (segment) q.segment = segment; if (search) q.search = search; if (assigned) q.assigned = assigned;
    try {
      const { data } = await api.get("/students", { params: q });
      setStudents(data);
    } finally { setLoading(false); }
  };

  useEffect(() => { fetchList(); /* eslint-disable-next-line */ }, [segment, assigned]);
  useEffect(() => {
    const t = setTimeout(fetchList, 300);
    return () => clearTimeout(t);
  // eslint-disable-next-line
  }, [search]);

  const counts = useMemo(() => {
    const c = { all: students.length, hot: 0, warm: 0, cold: 0, lost: 0 };
    students.forEach((s) => { c[s.segment]++; });
    return c;
  }, [students]);

  const setSeg = (s) => {
    setSegment(s);
    if (s) setParams({ segment: s }); else setParams({});
  };

  return (
    <Layout>
      <div className="px-10 py-10 max-w-7xl">
        <div className="flex items-end justify-between mb-8">
          <div>
            <div className="label-eyebrow mb-3">Pipeline</div>
            <h1 className="font-serif text-5xl font-bold tracking-tight">Students</h1>
            <p className="text-ink-700 mt-2">Segment, prioritise, and re-engage with AI assistance.</p>
          </div>
          {isOwner && (
            <button onClick={() => setImportOpen(true)} className="btn-secondary mr-2" data-testid="import-csv-btn">Import CSV</button>
          )}
          <button onClick={() => setModal(true)} className="btn-primary flex items-center gap-2" data-testid="new-student-btn">
            <Plus className="w-4 h-4" /> New student
          </button>
          {isOwner && importOpen && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid="import-modal">
              <div className="bg-white border border-line rounded-md w-full max-w-2xl p-7">
                <h3 className="font-serif text-2xl mb-2">Import students</h3>
                <p className="text-sm text-ink-700 mb-3">Paste CSV. First row = headers. Required: <code>full_name</code>. Optional: email, phone, country_interest, course_interest, budget_usd, segment, stage, notes.</p>
                <textarea data-testid="import-csv-text" value={csvText} onChange={(e) => setCsvText(e.target.value)} rows={10} className="input-flat font-mono text-xs" placeholder="full_name,email,country_interest,course_interest,budget_usd,segment&#10;Aarav Singh,aarav@x.com,United Kingdom,MBA,30000,warm" />
                <div className="flex justify-end gap-2 mt-4">
                  <button onClick={() => { setImportOpen(false); setCsvText(""); }} className="btn-secondary">Cancel</button>
                  <button data-testid="import-csv-submit" onClick={async () => {
                    try { const { data } = await api.post("/students/import", { csv_text: csvText }); toast.success(`Imported ${data.created} students${data.errors.length ? ` (${data.errors.length} errors)` : ""}`); setImportOpen(false); setCsvText(""); fetchList(); }
                    catch (e) { toast.error(e?.response?.data?.detail || "Import failed"); }
                  }} className="btn-primary">Import</button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2 mb-5">
          <button
            data-testid="filter-assigned-me"
            onClick={() => { setAssigned(assigned === "me" ? "" : "me"); }}
            className={`px-3 py-1.5 rounded-md text-sm border transition-colors ${
              assigned === "me" ? "border-brand bg-brand/10 text-brand" : "border-line hover:bg-surface-alt"
            }`}
          >
            Assigned to me
          </button>
          <span className="w-px h-5 bg-line mx-1" />
          {[
            { k: "", label: "All", count: counts.all, color: "#192839" },
            ...Object.entries(SEG).map(([k, v]) => ({ k, label: v.label, count: counts[k], color: v.text })),
          ].map((f) => (
            <button
              key={f.k || "all"}
              data-testid={`filter-${f.k || "all"}`}
              onClick={() => setSeg(f.k)}
              className={`px-3 py-1.5 rounded-md text-sm border transition-colors ${
                segment === f.k ? "border-brand bg-brand/10 text-brand" : "border-line hover:bg-surface-alt"
              }`}
            >
              {f.label} <span className="text-ink-500 ml-1">{f.count}</span>
            </button>
          ))}
          <div className="ml-auto relative">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-ink-500" strokeWidth={1.5} />
            <input
              value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by name…" data-testid="student-search"
              className="input-flat pl-9 w-64"
            />
          </div>
        </div>

        {/* Table */}
        <div className="bg-white border border-line rounded-md overflow-hidden">
          <table className="w-full text-sm" data-testid="students-table">
            <thead>
              <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                <th className="px-5 py-3 font-semibold">Student</th>
                <th className="px-5 py-3 font-semibold">Interest</th>
                <th className="px-5 py-3 font-semibold">Budget</th>
                <th className="px-5 py-3 font-semibold">Segment</th>
                <th className="px-5 py-3 font-semibold">Stage</th>
                <th className="px-5 py-3 font-semibold">Last contact</th>
                <th className="px-5 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {loading && <tr><td colSpan={8} className="px-5 py-10 text-center text-ink-500">Loading…</td></tr>}
              {!loading && students.length === 0 && (
                <tr><td colSpan={8} className="px-5 py-10 text-center text-ink-500">No students match. Try clearing filters.</td></tr>
              )}
              {students.map((s) => {
                const seg = SEG[s.segment];
                const days = s.last_contact_at ? Math.floor((Date.now() - new Date(s.last_contact_at)) / 86400000) : null;
                return (
                  <tr key={s.id} className="border-t border-line hover:bg-canvas/60 cursor-pointer transition-colors"
                      onClick={() => nav(`/students/${s.id}`)} data-testid={`student-row-${s.id}`}>
                    <td className="px-5 py-4">
                      <div className="font-medium text-ink-900">{s.full_name}</div>
                      <div className="text-xs text-ink-500">{s.email || "—"}</div>
                    </td>
                    <td className="px-5 py-4">
                      <div className="text-ink-900">{s.country_interest || "—"}</div>
                      <div className="text-xs text-ink-500">{s.course_interest || ""}</div>
                    </td>
                    <td className="px-5 py-4 text-ink-700">{s.budget_usd ? `$${s.budget_usd.toLocaleString()}` : "—"}</td>
                    <td className="px-5 py-4">
                      <span className="seg-pill" style={{ background: seg.bg, color: seg.text }}>{seg.label}</span>
                    </td>
                    <td className="px-5 py-4 text-ink-700 capitalize">{s.stage}</td>
                    <td className="px-5 py-4 text-ink-700 text-xs">{s.assigned_to_name || <span className="text-ink-500">Unassigned</span>}</td>
                    <td className="px-5 py-4 text-ink-700">
                      {days !== null ? <span className={days > 60 ? "text-destructive" : ""}>{days}d ago</span> : "—"}
                    </td>
                    <td className="px-5 py-4">
                      <Sparkles className="w-4 h-4 text-brand-ai" strokeWidth={1.5} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <NewStudentModal open={modal} onClose={() => setModal(false)} onCreated={() => fetchList()} />
    </Layout>
  );
}
