import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import { Plus, Pencil, Trash2, Save, X, Globe, ArrowRightLeft, BookMarked, Upload, Trash } from "lucide-react";
import CSVImportModal from "../components/CSVImportModal";
import ClearAllConfirm from "../components/ClearAllConfirm";

const FIELDS = ["IT", "Engineering", "Business", "Medical", "Hospitality", "Other"];
const BANDS = ["Low", "Medium", "High"];

const TABS = [
  { key: "destinations", label: "Destinations", icon: Globe },
  { key: "rules", label: "Re-Routing Rules", icon: ArrowRightLeft },
  { key: "shortlists", label: "University Shortlists", icon: BookMarked },
];

// -------- Destinations --------
function DestinationsPanel() {
  const [items, setItems] = useState([]);
  const [editing, setEditing] = useState(null);
  const [importOpen, setImportOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);

  const load = async () => {
    const { data } = await api.get("/admin/destinations");
    setItems(data);
  };
  useEffect(() => { load(); }, []);

  const blank = () => ({
    country_name: "",
    visa_approval_rate: 0,
    tuition_range: "",
    post_study_work: "",
    intake_months: [],
    key_advantages: "",
    last_verified_date: new Date().toISOString().slice(0, 10),
  });

  const save = async () => {
    try {
      const payload = { ...editing, visa_approval_rate: Number(editing.visa_approval_rate) };
      if (typeof payload.intake_months === "string") {
        payload.intake_months = payload.intake_months.split(",").map((s) => s.trim()).filter(Boolean);
      }
      if (editing.id) {
        await api.put(`/admin/destinations/${editing.id}`, payload);
      } else {
        await api.post("/admin/destinations", payload);
      }
      toast.success("Saved");
      setEditing(null);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Save failed");
    }
  };

  const del = async (id) => {
    if (!window.confirm("Delete destination?")) return;
    await api.delete(`/admin/destinations/${id}`);
    toast.success("Deleted");
    load();
  };

  return (
    <div data-testid="destinations-panel">
      <div className="flex justify-between items-center mb-4 flex-wrap gap-3">
        <p className="text-ink-700 text-sm">Admin-curated destinations. Counsellor recommendations pull from here.</p>
        <div className="flex gap-2 flex-wrap">
          <button onClick={() => setImportOpen(true)} className="btn-secondary flex items-center gap-2" data-testid="dest-import-btn">
            <Upload className="w-4 h-4" /> Import CSV
          </button>
          <button onClick={() => setClearOpen(true)} className="border border-destructive/40 text-destructive hover:bg-destructive/5 rounded-md px-4 py-2 font-medium transition-colors flex items-center gap-2" data-testid="dest-clear-btn">
            <Trash className="w-4 h-4" /> Clear all
          </button>
          <button onClick={() => setEditing(blank())} className="btn-primary flex items-center gap-2" data-testid="add-destination-btn">
            <Plus className="w-4 h-4" /> Add destination
          </button>
        </div>
      </div>

      {editing && (
        <div className="bg-white border border-line rounded-md p-6 mb-5" data-testid="destination-editor">
          <h3 className="font-serif text-2xl mb-4">{editing.id ? "Edit" : "New"} destination</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Country name</label>
              <input className="input-flat mt-1" value={editing.country_name} onChange={(e) => setEditing({ ...editing, country_name: e.target.value })} data-testid="dest-country" /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Visa approval rate (%)</label>
              <input type="number" step="0.1" className="input-flat mt-1" value={editing.visa_approval_rate} onChange={(e) => setEditing({ ...editing, visa_approval_rate: e.target.value })} data-testid="dest-visa" /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Tuition range</label>
              <input className="input-flat mt-1" value={editing.tuition_range} onChange={(e) => setEditing({ ...editing, tuition_range: e.target.value })} placeholder="$15,000 - $25,000/yr" /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Post-study work</label>
              <input className="input-flat mt-1" value={editing.post_study_work} onChange={(e) => setEditing({ ...editing, post_study_work: e.target.value })} placeholder="2 years" /></div>
            <div className="col-span-2"><label className="text-xs uppercase tracking-wide text-ink-500">Intake months (comma-separated)</label>
              <input className="input-flat mt-1" value={Array.isArray(editing.intake_months) ? editing.intake_months.join(", ") : editing.intake_months} onChange={(e) => setEditing({ ...editing, intake_months: e.target.value })} placeholder="September, January" /></div>
            <div className="col-span-2"><label className="text-xs uppercase tracking-wide text-ink-500">Key advantages</label>
              <textarea rows={3} className="input-flat mt-1" value={editing.key_advantages} onChange={(e) => setEditing({ ...editing, key_advantages: e.target.value })} /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Last verified date</label>
              <input type="date" className="input-flat mt-1" value={editing.last_verified_date} onChange={(e) => setEditing({ ...editing, last_verified_date: e.target.value })} /></div>
          </div>
          <div className="flex gap-2 mt-5">
            <button onClick={save} className="btn-primary flex items-center gap-2" data-testid="dest-save"><Save className="w-4 h-4" /> Save</button>
            <button onClick={() => setEditing(null)} className="btn-secondary flex items-center gap-2"><X className="w-4 h-4" /> Cancel</button>
          </div>
        </div>
      )}

      <div className="bg-white border border-line rounded-md overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
              <th className="px-5 py-3">Country</th>
              <th className="px-5 py-3">Visa Rate</th>
              <th className="px-5 py-3">Tuition</th>
              <th className="px-5 py-3">PSW</th>
              <th className="px-5 py-3">Intakes</th>
              <th className="px-5 py-3">Verified</th>
              <th className="px-5 py-3"></th>
            </tr>
          </thead>
          <tbody>
            {items.map((d) => (
              <tr key={d.id} className="border-t border-line" data-testid={`destination-row-${d.country_name}`}>
                <td className="px-5 py-3 font-medium">{d.country_name}</td>
                <td className="px-5 py-3">{d.visa_approval_rate}%</td>
                <td className="px-5 py-3 text-xs">{d.tuition_range}</td>
                <td className="px-5 py-3 text-xs">{d.post_study_work}</td>
                <td className="px-5 py-3 text-xs">{(d.intake_months || []).join(", ")}</td>
                <td className="px-5 py-3 text-xs text-ink-500">{d.last_verified_date}</td>
                <td className="px-5 py-3 text-right space-x-2">
                  <button onClick={() => setEditing(d)} className="text-ink-700 hover:text-brand"><Pencil className="w-4 h-4 inline" /></button>
                  <button onClick={() => del(d.id)} className="text-ink-700 hover:text-destructive"><Trash2 className="w-4 h-4 inline" /></button>
                </td>
              </tr>
            ))}
            {items.length === 0 && <tr><td colSpan={7} className="px-5 py-8 text-center text-ink-500">No destinations yet.</td></tr>}
          </tbody>
        </table>
      </div>

      <CSVImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        onImported={load}
        title="Import destinations from CSV"
        endpoint="/admin/destinations/import"
        collectionLabel="destination"
        testIdPrefix="dest-import"
        templateHeader="country_name,visa_approval_rate,tuition_range,post_study_work,intake_months,key_advantages,last_verified_date"
        templateExampleRow={'Ireland,92,"$18,000 - $28,000/yr","2 years (Stamp 1G)","September, January",Tech hubs + EU mobility,2026-01-15'}
      />
      <ClearAllConfirm
        open={clearOpen}
        onClose={() => setClearOpen(false)}
        onCleared={load}
        endpoint="/admin/destinations/all"
        collectionLabel="destinations"
        warning="Re-routing rules and university shortlists reference destinations by name. After clearing destinations, those rows will fail validation until you re-import destinations first. Recommended order to wipe: shortlists → rules → destinations."
        testIdPrefix="dest-clear"
      />
    </div>
  );
}

// -------- Rules --------
function RulesPanel() {
  const [items, setItems] = useState([]);
  const [destinations, setDestinations] = useState([]);
  const [editing, setEditing] = useState(null);
  const [importOpen, setImportOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);

  const load = async () => {
    const [r, d] = await Promise.all([api.get("/admin/rerouting-rules"), api.get("/admin/destinations")]);
    setItems(r.data); setDestinations(d.data);
  };
  useEffect(() => { load(); }, []);

  const blank = () => ({
    original_destination: "",
    student_field: "IT",
    budget_band: "Medium",
    recommended_destination: "",
    reasoning: "",
    objection_scripts: [{ objection: "", response: "" }],
  });

  const save = async () => {
    try {
      const payload = { ...editing };
      payload.objection_scripts = payload.objection_scripts.filter((s) => s.objection && s.response);
      if (editing.id) await api.put(`/admin/rerouting-rules/${editing.id}`, payload);
      else await api.post("/admin/rerouting-rules", payload);
      toast.success("Saved");
      setEditing(null); load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Save failed"); }
  };

  const del = async (id) => {
    if (!window.confirm("Delete rule?")) return;
    await api.delete(`/admin/rerouting-rules/${id}`);
    toast.success("Deleted"); load();
  };

  const updateScript = (i, field, val) => {
    const arr = [...editing.objection_scripts];
    arr[i] = { ...arr[i], [field]: val };
    setEditing({ ...editing, objection_scripts: arr });
  };

  return (
    <div data-testid="rules-panel">
      <div className="flex justify-between items-center mb-4 flex-wrap gap-3">
        <p className="text-ink-700 text-sm">Maps a stalled profile (original + field + budget) to a recommended re-routing destination.</p>
        <div className="flex gap-2 flex-wrap">
          <button onClick={() => setImportOpen(true)} className="btn-secondary flex items-center gap-2" data-testid="rule-import-btn">
            <Upload className="w-4 h-4" /> Import CSV
          </button>
          <button onClick={() => setClearOpen(true)} className="border border-destructive/40 text-destructive hover:bg-destructive/5 rounded-md px-4 py-2 font-medium transition-colors flex items-center gap-2" data-testid="rule-clear-btn">
            <Trash className="w-4 h-4" /> Clear all
          </button>
          <button onClick={() => setEditing(blank())} className="btn-primary flex items-center gap-2" data-testid="add-rule-btn">
            <Plus className="w-4 h-4" /> Add rule
          </button>
        </div>
      </div>

      {editing && (
        <div className="bg-white border border-line rounded-md p-6 mb-5" data-testid="rule-editor">
          <h3 className="font-serif text-2xl mb-4">{editing.id ? "Edit" : "New"} re-routing rule</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-4">
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Original destination</label>
              <input className="input-flat mt-1" value={editing.original_destination} onChange={(e) => setEditing({ ...editing, original_destination: e.target.value })} placeholder="Canada" data-testid="rule-original" /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Student field</label>
              <select className="input-flat mt-1" value={editing.student_field} onChange={(e) => setEditing({ ...editing, student_field: e.target.value })} data-testid="rule-field">
                {FIELDS.map((f) => <option key={f}>{f}</option>)}
              </select></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Budget band</label>
              <select className="input-flat mt-1" value={editing.budget_band} onChange={(e) => setEditing({ ...editing, budget_band: e.target.value })} data-testid="rule-band">
                {BANDS.map((b) => <option key={b}>{b}</option>)}
              </select></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Recommended destination</label>
              <select className="input-flat mt-1" value={editing.recommended_destination} onChange={(e) => setEditing({ ...editing, recommended_destination: e.target.value })} data-testid="rule-recommended">
                <option value="">— pick a destination —</option>
                {destinations.map((d) => <option key={d.id} value={d.country_name}>{d.country_name}</option>)}
              </select></div>
            <div className="col-span-2"><label className="text-xs uppercase tracking-wide text-ink-500">Reasoning (why this profile recovers here)</label>
              <textarea rows={3} className="input-flat mt-1" value={editing.reasoning} onChange={(e) => setEditing({ ...editing, reasoning: e.target.value })} data-testid="rule-reasoning" /></div>
          </div>
          <div className="border-t border-line pt-4">
            <div className="flex justify-between items-center mb-2">
              <label className="text-xs uppercase tracking-wide text-ink-500">Objection scripts</label>
              <button onClick={() => setEditing({ ...editing, objection_scripts: [...editing.objection_scripts, { objection: "", response: "" }] })} className="text-sm text-brand">+ Add script</button>
            </div>
            <div className="space-y-3">
              {editing.objection_scripts.map((s, i) => (
                <div key={i} className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input className="input-flat" value={s.objection} onChange={(e) => updateScript(i, "objection", e.target.value)} placeholder="Objection" />
                  <input className="input-flat" value={s.response} onChange={(e) => updateScript(i, "response", e.target.value)} placeholder="Counsellor response" />
                </div>
              ))}
            </div>
          </div>
          <div className="flex gap-2 mt-5">
            <button onClick={save} className="btn-primary flex items-center gap-2" data-testid="rule-save"><Save className="w-4 h-4" /> Save</button>
            <button onClick={() => setEditing(null)} className="btn-secondary flex items-center gap-2"><X className="w-4 h-4" /> Cancel</button>
          </div>
        </div>
      )}

      <div className="bg-white border border-line rounded-md overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
              <th className="px-5 py-3">Original</th>
              <th className="px-5 py-3">Field</th>
              <th className="px-5 py-3">Budget</th>
              <th className="px-5 py-3">→ Recommended</th>
              <th className="px-5 py-3">Scripts</th>
              <th className="px-5 py-3"></th>
            </tr>
          </thead>
          <tbody>
            {items.map((r) => (
              <tr key={r.id} className="border-t border-line" data-testid={`rule-row-${r.id}`}>
                <td className="px-5 py-3 font-medium">{r.original_destination}</td>
                <td className="px-5 py-3">{r.student_field}</td>
                <td className="px-5 py-3">{r.budget_band}</td>
                <td className="px-5 py-3 text-brand font-medium">{r.recommended_destination}</td>
                <td className="px-5 py-3 text-xs text-ink-500">{(r.objection_scripts || []).length} script(s)</td>
                <td className="px-5 py-3 text-right space-x-2">
                  <button onClick={() => setEditing(r)} className="text-ink-700 hover:text-brand"><Pencil className="w-4 h-4 inline" /></button>
                  <button onClick={() => del(r.id)} className="text-ink-700 hover:text-destructive"><Trash2 className="w-4 h-4 inline" /></button>
                </td>
              </tr>
            ))}
            {items.length === 0 && <tr><td colSpan={6} className="px-5 py-8 text-center text-ink-500">No rules yet.</td></tr>}
          </tbody>
        </table>
      </div>

      <CSVImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        onImported={load}
        title="Import re-routing rules from CSV"
        endpoint="/admin/rerouting-rules/import"
        collectionLabel="rule"
        testIdPrefix="rule-import"
        templateHeader="original_destination,student_field,budget_band,recommended_destination,reasoning,objection_1,response_1,objection_2,response_2,objection_3,response_3"
        templateExampleRow={'Canada,IT,Medium,Ireland,"Same English-speaking PSW route at lower visa risk","Will my Indian degree be accepted?","Yes — all listed Irish unis accept 3-year Indian bachelors with 60%+.","Is the job market strong?","Dublin/Cork are Europe\'s tech hub — Google, Meta, Stripe HQ there.",,'}
      />
      <ClearAllConfirm
        open={clearOpen}
        onClose={() => setClearOpen(false)}
        onCleared={load}
        endpoint="/admin/rerouting-rules/all"
        collectionLabel="re-routing rules"
        warning="This removes every routing rule. The matching engine will return zero recommendations until you re-import."
        testIdPrefix="rule-clear"
      />
    </div>
  );
}

// -------- Shortlists --------
function ShortlistsPanel() {
  const [items, setItems] = useState([]);
  const [destinations, setDestinations] = useState([]);
  const [editing, setEditing] = useState(null);
  const [filterDest, setFilterDest] = useState("");
  const [importOpen, setImportOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);

  const load = async () => {
    const [s, d] = await Promise.all([
      api.get("/admin/university-shortlists", { params: filterDest ? { destination: filterDest } : {} }),
      api.get("/admin/destinations"),
    ]);
    setItems(s.data); setDestinations(d.data);
  };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, [filterDest]);

  const blank = () => ({
    destination: "",
    student_field: "IT",
    university_name: "",
    program_type: "",
    intake_deadline: "",
    india_acceptance_notes: "",
    eligibility_summary: "",
  });

  const save = async () => {
    try {
      if (editing.id) await api.put(`/admin/university-shortlists/${editing.id}`, editing);
      else await api.post("/admin/university-shortlists", editing);
      toast.success("Saved");
      setEditing(null); load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Save failed"); }
  };

  const del = async (id) => {
    if (!window.confirm("Delete shortlist entry?")) return;
    await api.delete(`/admin/university-shortlists/${id}`);
    toast.success("Deleted"); load();
  };

  return (
    <div data-testid="shortlists-panel">
      <div className="flex justify-between items-center mb-4 gap-3 flex-wrap">
        <p className="text-ink-700 text-sm">Curated university shortlist per destination + field. Keep it tight (10–15 entries).</p>
        <div className="flex gap-2 flex-wrap">
          <select className="input-flat" value={filterDest} onChange={(e) => setFilterDest(e.target.value)} data-testid="shortlist-filter-dest">
            <option value="">All destinations</option>
            {destinations.map((d) => <option key={d.id} value={d.country_name}>{d.country_name}</option>)}
          </select>
          <button onClick={() => setImportOpen(true)} className="btn-secondary flex items-center gap-2" data-testid="sl-import-btn">
            <Upload className="w-4 h-4" /> Import CSV
          </button>
          <button onClick={() => setClearOpen(true)} className="border border-destructive/40 text-destructive hover:bg-destructive/5 rounded-md px-4 py-2 font-medium transition-colors flex items-center gap-2" data-testid="sl-clear-btn">
            <Trash className="w-4 h-4" /> Clear all
          </button>
          <button onClick={() => setEditing(blank())} className="btn-primary flex items-center gap-2" data-testid="add-shortlist-btn">
            <Plus className="w-4 h-4" /> Add entry
          </button>
        </div>
      </div>

      {editing && (
        <div className="bg-white border border-line rounded-md p-6 mb-5" data-testid="shortlist-editor">
          <h3 className="font-serif text-2xl mb-4">{editing.id ? "Edit" : "New"} shortlist entry</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Destination</label>
              <select className="input-flat mt-1" value={editing.destination} onChange={(e) => setEditing({ ...editing, destination: e.target.value })} data-testid="sl-dest">
                <option value="">— pick a destination —</option>
                {destinations.map((d) => <option key={d.id} value={d.country_name}>{d.country_name}</option>)}
              </select></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Student field</label>
              <select className="input-flat mt-1" value={editing.student_field} onChange={(e) => setEditing({ ...editing, student_field: e.target.value })} data-testid="sl-field">
                {FIELDS.map((f) => <option key={f}>{f}</option>)}
              </select></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">University name</label>
              <input className="input-flat mt-1" value={editing.university_name} onChange={(e) => setEditing({ ...editing, university_name: e.target.value })} data-testid="sl-uni" /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Program type</label>
              <input className="input-flat mt-1" value={editing.program_type} onChange={(e) => setEditing({ ...editing, program_type: e.target.value })} placeholder="MSc Computer Science" /></div>
            <div><label className="text-xs uppercase tracking-wide text-ink-500">Intake deadline</label>
              <input className="input-flat mt-1" value={editing.intake_deadline} onChange={(e) => setEditing({ ...editing, intake_deadline: e.target.value })} placeholder="31 July 2026" /></div>
            <div></div>
            <div className="col-span-2"><label className="text-xs uppercase tracking-wide text-ink-500">India acceptance notes</label>
              <textarea rows={2} className="input-flat mt-1" value={editing.india_acceptance_notes} onChange={(e) => setEditing({ ...editing, india_acceptance_notes: e.target.value })} /></div>
            <div className="col-span-2"><label className="text-xs uppercase tracking-wide text-ink-500">Eligibility summary</label>
              <textarea rows={2} className="input-flat mt-1" value={editing.eligibility_summary} onChange={(e) => setEditing({ ...editing, eligibility_summary: e.target.value })} /></div>
          </div>
          <div className="flex gap-2 mt-5">
            <button onClick={save} className="btn-primary flex items-center gap-2" data-testid="sl-save"><Save className="w-4 h-4" /> Save</button>
            <button onClick={() => setEditing(null)} className="btn-secondary flex items-center gap-2"><X className="w-4 h-4" /> Cancel</button>
          </div>
        </div>
      )}

      <div className="bg-white border border-line rounded-md overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
              <th className="px-5 py-3">University</th>
              <th className="px-5 py-3">Destination</th>
              <th className="px-5 py-3">Field</th>
              <th className="px-5 py-3">Program</th>
              <th className="px-5 py-3">Deadline</th>
              <th className="px-5 py-3"></th>
            </tr>
          </thead>
          <tbody>
            {items.map((s) => (
              <tr key={s.id} className="border-t border-line" data-testid={`shortlist-row-${s.id}`}>
                <td className="px-5 py-3 font-medium">{s.university_name}</td>
                <td className="px-5 py-3">{s.destination}</td>
                <td className="px-5 py-3">{s.student_field}</td>
                <td className="px-5 py-3 text-xs">{s.program_type}</td>
                <td className="px-5 py-3 text-xs">{s.intake_deadline}</td>
                <td className="px-5 py-3 text-right space-x-2">
                  <button onClick={() => setEditing(s)} className="text-ink-700 hover:text-brand"><Pencil className="w-4 h-4 inline" /></button>
                  <button onClick={() => del(s.id)} className="text-ink-700 hover:text-destructive"><Trash2 className="w-4 h-4 inline" /></button>
                </td>
              </tr>
            ))}
            {items.length === 0 && <tr><td colSpan={6} className="px-5 py-8 text-center text-ink-500">No entries.</td></tr>}
          </tbody>
        </table>
      </div>

      <CSVImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        onImported={load}
        title="Import university shortlists from CSV"
        endpoint="/admin/university-shortlists/import"
        collectionLabel="shortlist entry"
        testIdPrefix="sl-import"
        templateHeader="destination,student_field,university_name,program_type,intake_deadline,india_acceptance_notes,eligibility_summary"
        templateExampleRow={'Ireland,IT,Trinity College Dublin,MSc Computer Science,31 July 2026,"Accepts 3-yr Indian Bachelor with 65%+","BSc CS / IT or equivalent · IELTS 6.5"'}
      />
      <ClearAllConfirm
        open={clearOpen}
        onClose={() => setClearOpen(false)}
        onCleared={load}
        endpoint="/admin/university-shortlists/all"
        collectionLabel="university shortlists"
        warning="This removes every shortlist row. Counsellor recommendations will show empty university lists until you re-import."
        testIdPrefix="sl-clear"
      />
    </div>
  );
}

export default function RerouteAdmin() {
  const [tab, setTab] = useState("destinations");
  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="label-eyebrow mb-3">Platform · Re-Routing Engine</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight mb-2">Destination intelligence</h1>
        <p className="text-ink-700 mb-7 max-w-2xl">
          Curate the destination data, re-routing rules and university shortlists that power the
          counsellor-facing Recovery Recommendations. The matching engine is deterministic — facts
          come only from this admin data, never from an LLM.
        </p>

        <div className="flex gap-2 border-b border-line mb-6">
          {TABS.map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.key}
                onClick={() => setTab(t.key)}
                data-testid={`tab-${t.key}`}
                className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors flex items-center gap-2 ${
                  tab === t.key ? "border-brand text-brand" : "border-transparent text-ink-700 hover:text-ink-900"
                }`}
              >
                <Icon className="w-4 h-4" /> {t.label}
              </button>
            );
          })}
        </div>

        {tab === "destinations" && <DestinationsPanel />}
        {tab === "rules" && <RulesPanel />}
        {tab === "shortlists" && <ShortlistsPanel />}
      </div>
    </Layout>
  );
}
