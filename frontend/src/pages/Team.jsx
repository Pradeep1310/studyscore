import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import { useAuth } from "../lib/auth";
import { Mail, UserPlus, X } from "lucide-react";

const ROLES = ["counsellor", "manager", "staff"];

function InviteModal({ open, onClose, onCreated }) {
  const [form, setForm] = useState({ full_name: "", email: "", role: "counsellor" });
  const [sending, setSending] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  if (!open) return null;
  const submit = async (e) => {
    e.preventDefault();
    setSending(true);
    try {
      const { data } = await api.post("/team/invite", form);
      if (data.invite_email_sent) {
        toast.success(`Invite sent to ${form.email} — link valid 72 hours`);
      } else {
        toast.error(data.warning || `Invite created for ${form.email}, but the email could not be sent. Use Resend invite to try again.`);
      }
      onCreated(); onClose();
      setForm({ full_name: "", email: "", role: "counsellor" });
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not send invite. Try again.");
    } finally { setSending(false); }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid="invite-modal">
      <form onSubmit={submit} className="bg-white border border-line rounded-md w-full max-w-md p-7">
        <div className="flex items-center justify-between mb-2">
          <h3 className="font-serif text-2xl">Invite teammate</h3>
          <button type="button" onClick={onClose} aria-label="Close"><X className="w-5 h-5" /></button>
        </div>
        <p className="text-sm text-ink-700 mb-5">
          We’ll email them an invite link, valid for 72 hours. They set their own password — no temp password to share.
        </p>
        <label className="text-sm font-medium">Full name</label>
        <input className="input-flat mt-1 mb-3" required value={form.full_name} onChange={set("full_name")} data-testid="invite-name" />
        <label className="text-sm font-medium">Email</label>
        <input type="email" className="input-flat mt-1 mb-3" required value={form.email} onChange={set("email")} data-testid="invite-email" />
        <label className="text-sm font-medium">Role</label>
        <select className="input-flat mt-1 mb-5" value={form.role} onChange={set("role")} data-testid="invite-role">
          {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="btn-secondary" disabled={sending}>Cancel</button>
          <button type="submit" className="btn-primary flex items-center gap-2" disabled={sending} data-testid="invite-submit">
            <Mail className="w-4 h-4" /> {sending ? "Sending…" : "Send invite"}
          </button>
        </div>
      </form>
    </div>
  );
}

function StatusPill({ s }) {
  if (s.invite_pending) {
    return <span className="seg-pill" style={{ background: "#FEF3D8", color: "#9A6206" }}>Invite pending</span>;
  }
  if (s.is_active === false) {
    return <span className="seg-pill" style={{ background: "#EEF1F6", color: "#5B6B7F" }}>Deactivated</span>;
  }
  return <span className="seg-pill" style={{ background: "#E2F3E9", color: "#177245" }}>Active</span>;
}

export default function Team() {
  const { user } = useAuth();
  const [stats, setStats] = useState([]);
  const [modal, setModal] = useState(false);
  const [loading, setLoading] = useState(true);
  const [resending, setResending] = useState(null);
  const canManage = ["agency_owner", "manager"].includes(user.role);

  const load = async () => {
    if (!canManage) {
      // counsellor/staff: skip analytics fetch (would be 403); show team roster from /team/users
      try {
        const { data } = await api.get("/team/users");
        const roster = data.filter((u) => u.role !== "super_admin").map((u) => ({
          user_id: u.id, name: u.full_name, role: u.role, email: u.email,
          is_active: u.is_active, invite_pending: u.invite_pending,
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

  const resend = async (s) => {
    setResending(s.user_id);
    try {
      const { data } = await api.post(`/team/users/${s.user_id}/resend-invite`);
      if (data.invite_email_sent) {
        toast.success(`Invite re-sent to ${s.email || s.name} — new link valid 72 hours`);
      } else {
        toast.error(data.warning || "Invite email could not be sent. Try again.");
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not resend invite. Try again.");
    } finally { setResending(null); }
  };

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
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3">Assigned</th>
                <th className="px-5 py-3">Hot</th>
                <th className="px-5 py-3">Enrolled</th>
                <th className="px-5 py-3">Conversion</th>
                <th className="px-5 py-3">Avg Score</th>
                {canManage && <th className="px-5 py-3">Action</th>}
              </tr>
            </thead>
            <tbody>
              {loading && <tr><td colSpan={canManage ? 9 : 8} className="px-5 py-10 text-center text-ink-500">Loading…</td></tr>}
              {!loading && stats.map((s) => (
                <tr key={s.user_id} className="border-t border-line" data-testid={`team-row-${s.user_id}`}>
                  <td className="px-5 py-3 font-medium">
                    {s.name}
                    {s.email && <div className="text-xs font-normal text-ink-500">{s.email}</div>}
                  </td>
                  <td className="px-5 py-3"><span className="seg-pill" style={{ background: "#F4F7FD", color: "#5B6B7F" }}>{s.role.replace("_", " ")}</span></td>
                  <td className="px-5 py-3"><StatusPill s={s} /></td>
                  <td className="px-5 py-3 font-serif text-lg">{s.assigned ?? "—"}</td>
                  <td className="px-5 py-3 text-brand">{s.hot ?? "—"}</td>
                  <td className="px-5 py-3">{s.enrolled ?? "—"}</td>
                  <td className="px-5 py-3">{s.conversion !== null && s.conversion !== undefined ? `${s.conversion}%` : "—"}</td>
                  <td className="px-5 py-3">
                    {s.avg_score !== null && s.avg_score !== undefined ? (
                      <span style={{ color: s.avg_score >= 60 ? "#B3261E" : s.avg_score >= 30 ? "#9A6206" : "#5B6B7F" }}>
                        {s.avg_score}
                      </span>
                    ) : <span className="text-ink-500">—</span>}
                  </td>
                  {canManage && (
                    <td className="px-5 py-3">
                      {s.invite_pending ? (
                        <button
                          onClick={() => resend(s)}
                          disabled={resending === s.user_id}
                          className="btn-secondary text-xs px-3 py-1.5 disabled:opacity-50"
                          data-testid={`resend-invite-${s.user_id}`}
                        >
                          {resending === s.user_id ? "Sending…" : "Resend invite"}
                        </button>
                      ) : <span className="text-ink-500">—</span>}
                    </td>
                  )}
                </tr>
              ))}
              {!loading && stats.length === 0 && <tr><td colSpan={canManage ? 9 : 8} className="px-5 py-10 text-center text-ink-500">No team data yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
      <InviteModal open={modal} onClose={() => setModal(false)} onCreated={load} />
    </Layout>
  );
}
