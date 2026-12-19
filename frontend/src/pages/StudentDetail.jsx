import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { useAuth } from "../lib/auth";
import { toast } from "sonner";
import { ArrowLeft, Sparkles, Mail, MessageCircle, Lightbulb, Compass, Target, Copy, Check, Send, Bell, Calendar, Gauge, Trash2 } from "lucide-react";
import RerouteRecommendations from "../components/RerouteRecommendations";
import StudentDocuments from "../components/StudentDocuments";
import { sourceLabel, friendlyAiError } from "../lib/labels";

const SEG = {
  hot:  { label: "Hot",  bg: "#FDECEA", text: "#B3261E" },
  warm: { label: "Warm", bg: "#FEF3D8", text: "#9A6206" },
  cold: { label: "Cold", bg: "#EAF0FF", text: "#2449D6" },
  lost: { label: "Lost", bg: "#E3E9F2", text: "#34465E" },
};

const TASKS = [
  { key: "recommend",   label: "Country & uni picks", icon: Compass },
  { key: "whatsapp",    label: "WhatsApp script",     icon: MessageCircle },
  { key: "email",       label: "Re-engagement email", icon: Mail },
  { key: "objection",   label: "Objection handling",  icon: Lightbulb },
  { key: "next_action", label: "Best next action",    icon: Target },
];

const STAGES = ["inquiry", "shortlisting", "applying", "offer", "visa", "enrolled"];

export default function StudentDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user } = useAuth();
  const [student, setStudent] = useState(null);
  const [loading, setLoading] = useState(true);
  const [aiTask, setAiTask] = useState(null);
  const [aiOutput, setAiOutput] = useState("");
  const [aiLoading, setAiLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [sending, setSending] = useState(false);
  const [reminderDate, setReminderDate] = useState("");
  const [reminderNote, setReminderNote] = useState("");
  const [emailSubject, setEmailSubject] = useState("Following up on your study abroad plans");
  const [scoring, setScoring] = useState(false);
  const [teamUsers, setTeamUsers] = useState([]);

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get(`/students/${id}`);
      setStudent(data);
    } catch { toast.error("Could not load student"); nav("/students"); }
    finally { setLoading(false); }
  };

  useEffect(() => {
    load();
    api.get("/team/users").then((r) => setTeamUsers(r.data)).catch(() => {});
  // eslint-disable-next-line
  }, [id]);

  const assign = async (userId) => {
    try {
      await api.put(`/students/${id}/assign`, { user_id: userId || null });
      toast.success("Assignment updated"); load();
    } catch { toast.error("Failed"); }
  };

  const runAI = async (task) => {
    setAiTask(task); setAiOutput(""); setAiLoading(true);
    try {
      const { data } = await api.post("/ai/counsellor", { student_id: id, task });
      setAiOutput(data.output);
    } catch (e) {
      toast.error(friendlyAiError());
    } finally { setAiLoading(false); }
  };

  const updateField = async (patch) => {
    try {
      const { data } = await api.put(`/students/${id}`, patch);
      setStudent(data); toast.success("Updated");
    } catch { toast.error("Update failed"); }
  };

  const copy = async () => {
    await navigator.clipboard.writeText(aiOutput);
    setCopied(true); setTimeout(() => setCopied(false), 1500);
  };

  const sendWhatsApp = async () => {
    if (!aiOutput) return;
    setSending(true);
    try {
      const { data } = await api.post(`/students/${id}/whatsapp`, { message: aiOutput });
      toast.success(`WhatsApp sent (${data.status})`); load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Send failed");
    } finally { setSending(false); }
  };

  const sendEmail = async () => {
    if (!aiOutput) return;
    setSending(true);
    try {
      const { data } = await api.post(`/students/${id}/email`, { subject: emailSubject, body: aiOutput });
      if (data.status === "not_configured") toast.message("Draft saved — configure SendGrid to send", { description: data.message });
      else toast.success("Email sent");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Send failed");
    } finally { setSending(false); }
  };

  const addReminder = async () => {
    if (!reminderDate) { toast.error("Pick a date"); return; }
    try {
      await api.post("/reminders", { student_id: id, due_at: new Date(reminderDate).toISOString(), note: reminderNote });
      toast.success("Reminder set");
      setReminderDate(""); setReminderNote(""); load();
    } catch { toast.error("Failed"); }
  };

  const computeScore = async () => {
    setScoring(true);
    try {
      const { data } = await api.post(`/students/${id}/recovery-score`);
      toast.success(`Recovery Score: ${data.score}`);
      load();
    } catch (e) {
      toast.error(friendlyAiError());
    } finally { setScoring(false); }
  };

  if (loading || !student) return <Layout><div className="p-8 text-ink-500">Loading…</div></Layout>;
  const seg = SEG[student.segment];
  const isOwner = user?.role === "agency_owner";

  const purge = async () => {
    const first = window.prompt(
      `GDPR / DPDP purge — hard delete ${student.full_name}?\n\n` +
      `This will:\n` +
      `  • Permanently delete the student record\n` +
      `  • Ask Google Ads + Meta to remove the hashed identifiers from your custom audience\n` +
      `  • Write an immutable entry to the audit log\n\n` +
      `Type PURGE to confirm.`
    );
    if (first !== "PURGE") { toast.info("Remove cancelled."); return; }

    try {
      const { data } = await api.delete(`/students/${student.id}/purge`);
      const providers = (data.providers_notified || []).join(" + ") || "no providers";
      toast.success(
        `Student removed. ${data.hashed_identifiers_queued_for_removal} hashed identifier(s) queued for removal.`,
        { description: `Providers notified: ${providers}. Audit log updated.` }
      );
      nav("/students");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Remove failed");
    }
  };

  return (
    <Layout>
      <div className="px-10 py-8 max-w-7xl">
        <button onClick={() => nav("/students")} className="text-sm text-ink-500 hover:text-ink-900 flex items-center gap-1.5 mb-6" data-testid="back-btn">
          <ArrowLeft className="w-4 h-4" /> Back to pipeline
        </button>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left: profile */}
          <div className="lg:col-span-2 space-y-6">
            <div className="bg-white border border-line rounded-md p-7" data-testid="student-card">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="label-eyebrow mb-2">Student profile</div>
                  <h1 className="font-serif text-4xl font-bold tracking-tight">{student.full_name}</h1>
                  <div className="text-ink-700 mt-1 text-sm">{student.email || "—"} · {student.phone || "no phone"}</div>
                </div>
                <div className="flex items-start gap-2 flex-shrink-0">
                  <span className="seg-pill" style={{ background: seg.bg, color: seg.text }}>{seg.label}</span>
                  {isOwner && (
                    <button
                      onClick={purge}
                      className="text-xs text-destructive hover:bg-destructive/5 rounded-md px-2 py-1 flex items-center gap-1 border border-destructive/20"
                      data-testid="purge-student-btn"
                      title="Remove student permanently (GDPR / DPDP) + remove from ads audiences"
                    >
                      <Trash2 className="w-3 h-3" strokeWidth={1.5} /> Remove
                    </button>
                  )}
                </div>
              </div>

              {/* Recovery Score block */}
              <div className="mt-6 p-4 bg-canvas border border-line rounded-md flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-4" data-testid="score-block">
                <div className="flex-shrink-0">
                  <Gauge className="w-5 h-5 text-brand-ai" strokeWidth={1.5} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="label-eyebrow whitespace-nowrap" style={{ color: "#2449D6" }}>AI Recovery Score</div>
                  {typeof student.recovery_score === "number" ? (
                    <>
                      <div className="font-serif text-3xl font-bold tracking-tight leading-none mt-1" data-testid="score-value">
                        {student.recovery_score}
                        <span className="text-base text-ink-500"> / 100</span>
                      </div>
                      {student.recovery_reason && <div className="text-xs text-ink-700 mt-1.5 line-clamp-2">{student.recovery_reason}</div>}
                    </>
                  ) : (
                    <div className="text-sm text-ink-500 mt-1">Not yet scored.</div>
                  )}
                </div>
                <button onClick={computeScore} disabled={scoring} className="btn-ai flex-shrink-0 self-start sm:self-auto" data-testid="score-btn">
                  <Sparkles className="w-3.5 h-3.5" strokeWidth={1.5} />
                  {scoring ? "Scoring…" : typeof student.recovery_score === "number" ? "Recompute" : "Score now"}
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-5 mt-7 border-t border-line pt-5">
                <div>
                  <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-1">Country interest</div>
                  <div className="font-medium">{student.country_interest || "—"}</div>
                </div>
                <div>
                  <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-1">Course</div>
                  <div className="font-medium">{student.course_interest || "—"}</div>
                </div>
                <div>
                  <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-1">Budget</div>
                  <div className="font-medium">{student.budget_usd ? `$${student.budget_usd.toLocaleString()}/yr` : "—"}</div>
                </div>
                <div>
                  <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-1">Source</div>
                  <div className="font-medium">{sourceLabel(student.source)}</div>
                </div>
              </div>

              {student.notes && (
                <div className="mt-5 p-4 bg-surface-alt/60 border border-line rounded-md">
                  <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-1">Counsellor notes</div>
                  <div className="text-sm text-ink-900">{student.notes}</div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-5">
                <div>
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Segment</label>
                  <select className="input-flat mt-1" value={student.segment} onChange={(e) => updateField({ segment: e.target.value })} data-testid="seg-select">
                    {Object.keys(SEG).map((s) => <option key={s} value={s}>{SEG[s].label}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Stage</label>
                  <select className="input-flat mt-1" value={student.stage} onChange={(e) => updateField({ stage: e.target.value })} data-testid="stage-select">
                    {STAGES.map((s) => <option key={s} value={s}>{s.charAt(0).toUpperCase() + s.slice(1)}</option>)}
                  </select>
                </div>
                <div className="col-span-2">
                  <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Assigned to</label>
                  <select
                    className="input-flat mt-1" value={student.assigned_to || ""}
                    onChange={(e) => assign(e.target.value)} data-testid="assign-select"
                  >
                    <option value="">Unassigned</option>
                    {teamUsers.filter((u) => u.role !== "super_admin").map((u) => (
                      <option key={u.id} value={u.id}>{`${u.full_name} - ${u.role}`}</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* Destination Re-Routing Recommendations */}
            <RerouteRecommendations student={student} onStudentUpdate={load} />

            {/* Documents */}
            <StudentDocuments studentId={student.id} />

            {/* Reminder */}
            <div className="bg-white border border-line rounded-md p-7" data-testid="reminder-card">
              <div className="flex items-center gap-2 mb-1">
                <Bell className="w-4 h-4 text-brand" strokeWidth={1.5} />
                <div className="label-eyebrow">Follow-up reminder</div>
              </div>
              <h3 className="font-serif text-2xl mb-4">Set a nudge</h3>
              <div className="grid grid-cols-2 gap-3">
                <div className="col-span-2 sm:col-span-1">
                  <label className="text-xs text-ink-500 uppercase tracking-[0.12em]">Date</label>
                  <input type="date" value={reminderDate} onChange={(e) => setReminderDate(e.target.value)} className="input-flat mt-1" data-testid="reminder-date" />
                </div>
                <div className="col-span-2 sm:col-span-1">
                  <label className="text-xs text-ink-500 uppercase tracking-[0.12em]">Note</label>
                  <input value={reminderNote} onChange={(e) => setReminderNote(e.target.value)} placeholder="Call about UK scholarship…" className="input-flat mt-1" data-testid="reminder-note" />
                </div>
              </div>
              <button onClick={addReminder} className="btn-primary mt-4 flex items-center gap-2 text-sm" data-testid="reminder-add">
                <Calendar className="w-4 h-4" strokeWidth={1.5} /> Add reminder
              </button>
            </div>

            {/* Timeline */}
            <div className="bg-white border border-line rounded-md p-7" data-testid="timeline-card">
              <div className="label-eyebrow mb-3">Activity</div>
              <h3 className="font-serif text-2xl mb-5">Timeline</h3>
              <div className="space-y-4">
                {(student.timeline || []).slice().reverse().map((t, i) => (
                  <div key={i} className="flex gap-3">
                    <div className="w-1.5 h-1.5 rounded-full bg-brand mt-2 flex-shrink-0" />
                    <div className="flex-1">
                      <div className="text-sm text-ink-900">{t.event}</div>
                      <div className="text-xs text-ink-500 mt-0.5">{t.by} · {new Date(t.at).toLocaleString()}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Right: AI Counsellor */}
          <aside className="lg:sticky lg:top-6 self-start bg-[#FFFFFF] border border-line rounded-md overflow-hidden" data-testid="ai-counsellor-panel">
            <div className="h-1 bg-brand-ai" />
            <div className="p-6">
              <div className="flex items-center gap-2 mb-1">
                <Sparkles className="w-4 h-4 text-brand-ai" strokeWidth={1.5} />
                <div className="label-eyebrow" style={{ color: "#2449D6" }}>AI Counsellor</div>
              </div>
              <h3 className="font-serif text-2xl leading-tight mb-2">What should we do for {student.full_name.split(" ")[0]}?</h3>
              <p className="text-sm text-ink-700 mb-5">
                AI analyses the profile and drafts personalised actions.
              </p>

              <div className="space-y-2 mb-5">
                {TASKS.map((t) => {
                  const Icon = t.icon;
                  return (
                    <button
                      key={t.key}
                      onClick={() => runAI(t.key)}
                      disabled={aiLoading}
                      data-testid={`ai-${t.key}`}
                      className={`w-full text-left px-3 py-2.5 rounded-md border transition-colors flex items-center gap-2.5 text-sm ${
                        aiTask === t.key ? "border-brand-ai bg-brand-ai/10" : "border-line bg-white hover:border-brand-ai/60"
                      } disabled:opacity-60`}
                    >
                      <Icon className="w-4 h-4 text-brand-ai" strokeWidth={1.5} />
                      <span className="font-medium">{t.label}</span>
                    </button>
                  );
                })}
              </div>

              {(aiLoading || aiOutput) && (
                <div className="border-t border-line pt-5" data-testid="ai-output">
                  <div className="flex items-center justify-between mb-2">
                    <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500">
                      Output · {TASKS.find((t) => t.key === aiTask)?.label}
                    </div>
                    {aiOutput && (
                      <button onClick={copy} className="text-xs text-ink-700 hover:text-brand flex items-center gap-1" data-testid="ai-copy">
                        {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                        {copied ? "Copied" : "Copy"}
                      </button>
                    )}
                  </div>
                  {aiLoading && (
                    <div className="ai-shimmer font-medium">AI is drafting…</div>
                  )}
                  {aiOutput && !aiLoading && (
                    <>
                      <pre className="whitespace-pre-wrap text-sm text-ink-900 font-sans leading-relaxed">{aiOutput}</pre>
                      {(aiTask === "whatsapp" || aiTask === "email") && (
                        <div className="mt-4 pt-4 border-t border-line space-y-2">
                          {aiTask === "email" && (
                            <input
                              value={emailSubject} onChange={(e) => setEmailSubject(e.target.value)}
                              className="input-flat text-sm" placeholder="Email subject"
                              data-testid="email-subject"
                            />
                          )}
                          <button
                            onClick={aiTask === "whatsapp" ? sendWhatsApp : sendEmail}
                            disabled={sending || (aiTask === "whatsapp" && !student.phone) || (aiTask === "email" && !student.email)}
                            data-testid={`send-${aiTask}`}
                            className="btn-primary w-full flex items-center justify-center gap-2 text-sm"
                          >
                            <Send className="w-3.5 h-3.5" strokeWidth={1.5} />
                            {sending ? "Sending…" : aiTask === "whatsapp" ? `Send via WhatsApp${student.phone ? ` → ${student.phone}` : ""}` : "Send email"}
                          </button>
                          {aiTask === "whatsapp" && !student.phone && <div className="text-xs text-destructive">No phone number on file.</div>}
                          {aiTask === "email" && !student.email && <div className="text-xs text-destructive">No email on file.</div>}
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
          </aside>
        </div>
      </div>
    </Layout>
  );
}
