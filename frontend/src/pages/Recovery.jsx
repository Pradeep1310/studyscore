import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import { friendlyAiError } from "../lib/labels";
import { Bell, Check, AlertCircle, Flame, Sparkles, Send, Loader2 } from "lucide-react";

const SEG = {
  hot:  { label: "Hot",  bg: "#FDECEA", text: "#B3261E" },
  warm: { label: "Warm", bg: "#FEF3D8", text: "#9A6206" },
  cold: { label: "Cold", bg: "#EAF0FF", text: "#2449D6" },
  lost: { label: "Lost", bg: "#E3E9F2", text: "#34465E" },
};

const BUCKETS = [
  { key: "90d_plus", label: "90+ days dormant", color: "#B3261E" },
  { key: "60d", label: "60+ days dormant", color: "#305EFF" },
  { key: "30d", label: "30+ days dormant", color: "#E8A13D" },
  { key: "recent", label: "Cold/lost, contacted recently", color: "#5B6B7F" },
  { key: "unknown", label: "No contact date recorded", color: "#5B6B7F" },
];

export default function Recovery() {
  const [queue, setQueue] = useState(null);
  const [reminders, setReminders] = useState({ due_today: [], overdue: [], upcoming: [] });
  const [loading, setLoading] = useState(true);
  const [scoring, setScoring] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const nav = useNavigate();

  const load = async () => {
    setLoading(true);
    try {
      const [q, dt, od, up] = await Promise.all([
        api.get("/recovery/queue"),
        api.get("/reminders?scope=due_today"),
        api.get("/reminders?scope=overdue"),
        api.get("/reminders?scope=upcoming"),
      ]);
      setQueue(q.data);
      setReminders({ due_today: dt.data, overdue: od.data, upcoming: up.data });
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);

  const batchScore = async () => {
    setScoring(true);
    toast.message("AI scoring…", { description: "This may take a minute." });
    try {
      const { data } = await api.post("/recovery/batch-score");
      if (data.failed) {
        toast.error(friendlyAiError(), {
          description: `Scored ${data.scored} of ${data.total} students before it stopped.`,
        });
      } else {
        toast.success(`Scored ${data.scored} of ${data.total} students`);
      }
      load();
    } catch { toast.error(friendlyAiError()); }
    finally { setScoring(false); }
  };

  const syncBacklog = async () => {
    setSyncing(true);
    try {
      const { data } = await api.post("/recovery/sync-backlog");
      if (data.buffered === 0) {
        toast.info(data.message || "Nothing to sync yet.");
      } else {
        const providers = (data.providers || []).join(" + ");
        toast.success(
          `Successfully buffered ${data.buffered} existing cold leads for synchronization`,
          { description: `Providers queued: ${providers}. The background worker will deliver them within the next flush window.` }
        );
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const complete = async (id) => {
    try { await api.put(`/reminders/${id}/complete`); toast.success("Marked done"); load(); }
    catch { toast.error("Failed"); }
  };

  if (loading || !queue) return <Layout><div className="p-8 text-ink-500">Loading…</div></Layout>;

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between mb-2">
          <div>
            <div className="label-eyebrow mb-3">Pipeline · Recovery</div>
            <h1 className="font-serif text-4xl sm:text-5xl font-bold tracking-tight">Recovery Queue</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={syncBacklog}
              disabled={syncing || queue.total === 0}
              className="btn-secondary flex items-center gap-2"
              data-testid="sync-backlog-btn"
              title={queue.total === 0 ? "No dormant students to sync" : "Push all current cold/lost leads to your connected ads providers"}
            >
              {syncing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" strokeWidth={1.5} />}
              {syncing ? "Buffering…" : "Sync Existing Backlog to Ads"}
            </button>
            <button onClick={batchScore} disabled={scoring} className="btn-ai" data-testid="batch-score-btn">
              <Sparkles className="w-4 h-4" strokeWidth={1.5} />
              {scoring ? "Scoring…" : "Score all with AI"}
            </button>
          </div>
        </div>
        <p className="text-ink-700 mt-2 mb-8">
          {queue.total} cold/lost students grouped by how long they have been quiet. Tackle 90+ first.
        </p>

        {/* Reminders */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-10" data-testid="reminders-grid">
          {[
            { key: "due_today", label: "Due today", icon: Bell, items: reminders.due_today, color: "#305EFF" },
            { key: "overdue", label: "Overdue", icon: AlertCircle, items: reminders.overdue, color: "#B3261E" },
            { key: "upcoming", label: "Upcoming", icon: Bell, items: reminders.upcoming, color: "#5B6B7F" },
          ].map((g) => {
            const Icon = g.icon;
            return (
              <div key={g.key} className="bg-white border border-line rounded-md p-5" data-testid={`reminder-bucket-${g.key}`}>
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <Icon className="w-4 h-4" strokeWidth={1.5} style={{ color: g.color }} />
                    <span className="text-sm font-semibold">{g.label}</span>
                  </div>
                  <span className="font-serif text-2xl">{g.items.length}</span>
                </div>
                <div className="space-y-2 max-h-48 overflow-auto">
                  {g.items.length === 0 && <div className="text-xs text-ink-500 py-2">None</div>}
                  {g.items.slice(0, 5).map((r) => (
                    <div key={r.id} className="flex items-start justify-between gap-2 text-xs">
                      <button onClick={() => nav(`/students/${r.student_id}`)} className="text-left flex-1 hover:text-brand">
                        <div className="font-medium text-ink-900 truncate">{r.student_name}</div>
                        <div className="text-ink-500 truncate">{r.note || "(no note)"} · {r.due_at.slice(0, 10)}</div>
                      </button>
                      <button onClick={() => complete(r.id)} className="text-brand hover:text-brand-hover" data-testid={`reminder-complete-${r.id}`}>
                        <Check className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>

        {/* Dormancy buckets */}
        <div className="space-y-6">
          {BUCKETS.map((b) => {
            const items = queue.buckets[b.key] || [];
            return (
              <div key={b.key} className="bg-white border border-line rounded-md overflow-x-auto" data-testid={`bucket-${b.key}`}>
                <div className="px-5 py-3 border-b border-line flex items-center justify-between" style={{ background: `${b.color}15` }}>
                  <div className="flex items-center gap-2">
                    <Flame className="w-4 h-4" strokeWidth={1.5} style={{ color: b.color }} />
                    <span className="text-sm font-semibold" style={{ color: b.color }}>{b.label}</span>
                  </div>
                  <span className="text-xs text-ink-500">{items.length} students</span>
                </div>
                {items.length === 0 ? (
                  <div className="px-5 py-6 text-center text-xs text-ink-500">No students in this bucket.</div>
                ) : (
                  <table className="w-full text-sm">
                    <tbody>
                      {items.slice(0, 10).map((s) => {
                        const seg = SEG[s.segment];
                        const score = s.recovery_score;
                        return (
                          <tr key={s.id} className="border-t border-line hover:bg-canvas/60 cursor-pointer" onClick={() => nav(`/students/${s.id}`)} data-testid={`recovery-row-${s.id}`}>
                            <td className="px-3 sm:px-5 py-3 font-medium min-w-[7rem]">{s.full_name}</td>
                            <td className="px-3 sm:px-5 py-3 text-ink-700 hidden sm:table-cell">{s.country_interest || "—"}</td>
                            <td className="px-3 sm:px-5 py-3"><span className="seg-pill" style={{ background: seg.bg, color: seg.text }}>{seg.label}</span></td>
                            <td className="px-3 sm:px-5 py-3 text-destructive whitespace-nowrap">{typeof s.stale_days === "number" ? `${s.stale_days}d quiet` : "date unknown"}</td>
                            <td className="px-3 sm:px-5 py-3 hidden sm:table-cell">
                              {typeof score === "number" ? (
                                <span className="font-serif text-base" style={{ color: score >= 60 ? "#B3261E" : score >= 30 ? "#9A6206" : "#5B6B7F" }}>
                                  {score}
                                </span>
                              ) : (
                                <span className="text-xs text-ink-500">—</span>
                              )}
                            </td>
                            <td className="px-3 sm:px-5 py-3 text-brand text-xs whitespace-nowrap">Re-engage →</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            );
          })}
          {queue.total === 0 && <div className="text-center text-ink-500 py-12">No dormant students. Nice work.</div>}
        </div>
      </div>
    </Layout>
  );
}
