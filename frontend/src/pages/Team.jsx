import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import { useAuth } from "../lib/auth";
import { UserPlus, Users, X } from "lucide-react";

const ROLES = ["counsellor", "manager", "staff"];

function InviteModal({ open, onClose, onCreated }) {
  const [form, setForm] = useState({ full_name: "", email: "", password: "", role: "counsellor" });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  if (!open) return null;
  const submit = async (e) => {
    e.preventDefault();
    try {
      await api.post("/team/users", form);
      toast.success(`${form.full_name} added`);
      onCreated(); onClose();
      setForm({ full_name: "", email: "", password: "", role: "counsellor" });
    } catch (e) { toast.error(e?.response?.data?.detail || "Failed"); }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid="invite-modal">
      <form onSubmit={submit} className="bg-white border border-line rounded-md w-full max-w-md p-7">
        <div className="flex items-center justify-between mb-5">
          <h3 className="font-serif text-2xl">Invite teammate</h3>
          <button type="button" onClick={onClose}><X className="w-5 h-5" /></button>
        </div>
        <label className="text-sm font-medium">Full name</label>
        <input className="input-flat mt-1 mb-3" required value={form.full_name} onChange={set("full_name")} data-testid="invite-name" />
        <label className="text-sm font-medium">Email</label>
        <input type="email" className="input-flat mt-1 mb-3" required value={form.email} onChange={set("email")} data-testid="invite-email" />
        <label className="text-sm font-medium">Temp password</label>
        <input type="text" className="input-flat mt-1 mb-3" required minLength={6} value={form.password} onChange={set("password")} data-testid="invite-password" />
        <label className="text-sm font-medium">Role</label>
        <select className="input-flat mt-1 mb-5" value={form.role} onChange={set("role")} data-testid="invite-role">
          {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" className="btn-primary" data-testid="invite-submit">Add</button>
        </div>
      </form>
    </div>
  );
}

export default function Team() {
  const { user } = useAuth();
  const [stats, setStats] = useState([]);
  const [modal, setModal] = useState(false);
  const [loading, setLoading] = useState(true);
  const canManage = ["agency_owner", "manager"].includes(user.role);

  const load = async () => {
    if (!canManage) {
      // counsellor/staff: skip analytics fetch (would be 403); show team roster from /team/users
      try {
        const { data } = await api.get("/team/users");
        const roster = data.filter((u) => u.role !== "super_admin").map((u) => ({
          user_id: u.id, name: u.full_name, role: u.role,
          assigned: null, hot: null, enrolled: null, conversion: null, avg_score: null,
        }));
        setStats(roster);
      } catch {} finally { setLoading(false); }
      return;
    }
    setLoading(true);
    try {
      const { data } = await api.get("/analytics/team");
      setStats(data);
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between mb-8">
          <div>
            <div className="label-eyebrow mb-3">Operations · Team</div>
            <h1 className="font-serif text-4xl sm:text-5xl font-bold tracking-tight">Counsellor productivity</h1>
            <p className="text-ink-700 mt-2">Workload, conversion and AI score per teammate.</p>
          </div>
          {canManage && (
            <button onClick={() => setModal(true)} className="btn-primary flex items-center gap-2" data-testid="invite-btn">
              <UserPlus className="w-4 h-4" /> Invite teammate
            </button>
          )}
        </div>

        <div className="bg-white border border-line rounded-md overflow-x-auto" data-testid="team-table">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                <th className="px-5 py-3">Name</th>
                <th className="px-5 py-3">Role</th>
                <th className="px-5 py-3">Assigned</th>
                <th className="px-5 py-3">Hot</th>
                <th className="px-5 py-3">Enrolled</th>
                <th className="px-5 py-3">Conversion</th>
                <th className="px-5 py-3">Avg Score</th>
              </tr>
            </thead>
            <tbody>
              {loading && <tr><td colSpan={7} className="px-5 py-10 text-center text-ink-500">Loading…</td></tr>}
              {!loading && stats.map((s) => (
                <tr key={s.user_id} className="border-t border-line" data-testid={`team-row-${s.user_id}`}>
                  <td className="px-5 py-3 font-medium">{s.name}</td>
                  <td className="px-5 py-3"><span className="seg-pill" style={{ background: "#F4F7FD", color: "#5B6B7F" }}>{s.role.replace("_", " ")}</span></td>
                  <td className="px-5 py-3 font-serif text-lg">{s.assigned ?? "—"}</td>
                  <td className="px-5 py-3 text-brand">{s.hot ?? "—"}</td>
                  <td className="px-5 py-3">{s.enrolled ?? "—"}</td>
                  <td className="px-5 py-3">{s.conversion !== null ? `${s.conversion}%` : "—"}</td>
                  <td className="px-5 py-3">
                    {s.avg_score !== null && s.avg_score !== undefined ? (
                      <span style={{ color: s.avg_score >= 60 ? "#B3261E" : s.avg_score >= 30 ? "#9A6206" : "#5B6B7F" }}>
                        {s.avg_score}
                      </span>
                    ) : <span className="text-ink-500">—</span>}
                  </td>
                </tr>
              ))}
              {!loading && stats.length === 0 && <tr><td colSpan={7} className="px-5 py-10 text-center text-ink-500">No team data yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
      <InviteModal open={modal} onClose={() => setModal(false)} onCreated={load} />
    </Layout>
  );
}
