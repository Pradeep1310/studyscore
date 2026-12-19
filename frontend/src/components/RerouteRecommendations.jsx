import { useEffect, useState } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import { ArrowRightLeft, Sparkles, Copy, Check, MessageCircle, Mail, GraduationCap, Gauge } from "lucide-react";

export default function RerouteRecommendations({ student, onStudentUpdate }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [openRule, setOpenRule] = useState(null);
  const [drafting, setDrafting] = useState({ ruleId: null, channel: null });
  const [drafts, setDrafts] = useState({}); // { ruleId: { whatsapp, email } }
  const [copied, setCopied] = useState(null);
  const [scoring, setScoring] = useState(false);
  const [localScore, setLocalScore] = useState({
    score: student.recovery_score,
    reason: student.recovery_reason,
  });

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get(`/students/${student.id}/rerouting-recommendations`);
      setData(data);
      if (data.recommendations.length > 0) setOpenRule(data.recommendations[0].rule_id);
    } catch (e) {
      toast.error("Could not load recommendations");
    } finally { setLoading(false); }
  };

  useEffect(() => {
    setLocalScore({ score: student.recovery_score, reason: student.recovery_reason });
    load();
  // eslint-disable-next-line
  }, [student.id]);

  const computeScore = async () => {
    setScoring(true);
    try {
      const { data } = await api.post(`/students/${student.id}/recovery-score`);
      setLocalScore({ score: data.score, reason: data.reason });
      toast.success(`Recovery Score: ${data.score}`);
      if (onStudentUpdate) onStudentUpdate();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Score failed");
    } finally { setScoring(false); }
  };

  const draftMessage = async (ruleId, channel) => {
    setDrafting({ ruleId, channel });
    try {
      const { data } = await api.post(`/students/${student.id}/rerouting-message`, { rule_id: ruleId, channel });
      setDrafts((d) => ({ ...d, [ruleId]: { ...(d[ruleId] || {}), [channel]: data } }));
      toast.success(`Message drafted (${channel})`);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Drafting failed");
    } finally { setDrafting({ ruleId: null, channel: null }); }
  };

  const copy = async (text, key) => {
    await navigator.clipboard.writeText(text);
    setCopied(key);
    setTimeout(() => setCopied(null), 1500);
  };

  if (loading) {
    return (
      <div className="bg-white border border-line rounded-md p-7" data-testid="reroute-panel-loading">
        <p className="text-ink-500">Computing recommendations…</p>
      </div>
    );
  }

  if (!data || data.recommendations.length === 0) {
    return (
      <div className="bg-white border border-line rounded-md p-7" data-testid="reroute-panel-empty">
        <div className="flex items-center gap-2 mb-2">
          <ArrowRightLeft className="w-5 h-5 text-brand" />
          <div className="label-eyebrow">Recovery Recommendations</div>
        </div>
        <h3 className="font-serif text-2xl mb-2">No re-routing match yet</h3>
        <p className="text-ink-700 text-sm">
          Profile: {data?.matched_profile?.original_destination || "—"} ·{" "}
          {data?.matched_profile?.student_field} · {data?.matched_profile?.budget_band} budget.
          Ask a Super Admin to add a re-routing rule for this combination.
        </p>
      </div>
    );
  }

  return (
    <div className="bg-white border border-line rounded-md overflow-hidden" data-testid="reroute-panel">
      <div className="h-1 bg-brand" />
      <div className="p-6">
        <div className="flex items-center gap-2 mb-1">
          <ArrowRightLeft className="w-4 h-4 text-brand" />
          <div className="label-eyebrow">Recovery Recommendations</div>
        </div>
        <h3 className="font-serif text-2xl leading-tight mb-2">
          {data.recommendations.length} re-routing match{data.recommendations.length === 1 ? "" : "es"}
        </h3>
        <p className="text-sm text-ink-700 mb-5">
          Profile: <strong>{data.matched_profile.original_destination}</strong> ·{" "}
          <strong>{data.matched_profile.student_field}</strong> ·{" "}
          <strong>{data.matched_profile.budget_band}</strong> budget. Ranked by visa approval rate.
        </p>

        {/* Dual-signal banner: AI Recovery Score + best re-route */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-5" data-testid="dual-signal-banner">
          <div className="border border-line rounded-md p-4 bg-canvas/40 flex items-center gap-3" data-testid="score-signal">
            <Gauge className="w-5 h-5 text-brand-ai flex-shrink-0" strokeWidth={1.5} />
            <div className="flex-1 min-w-0">
              <div className="text-[10px] uppercase tracking-wide text-ink-500" style={{ color: "#2449D6" }}>
                Likelihood to convert
              </div>
              {typeof localScore.score === "number" ? (
                <>
                  <div className="font-serif text-2xl font-bold tracking-tight leading-none mt-0.5" data-testid="reroute-score-value">
                    {localScore.score}<span className="text-sm text-ink-500"> / 100</span>
                  </div>
                  {localScore.reason && (
                    <div className="text-[11px] text-ink-700 mt-1 line-clamp-2">{localScore.reason}</div>
                  )}
                </>
              ) : (
                <div className="text-xs text-ink-500 mt-0.5">Not scored yet.</div>
              )}
            </div>
            <button
              onClick={computeScore}
              disabled={scoring}
              className="btn-ai flex-shrink-0"
              data-testid="reroute-score-btn"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {scoring ? "…" : typeof localScore.score === "number" ? "Recompute" : "Score"}
            </button>
          </div>
          <div className="border border-line rounded-md p-4 bg-canvas/40 flex items-center gap-3" data-testid="best-reroute-signal">
            <ArrowRightLeft className="w-5 h-5 text-brand flex-shrink-0" strokeWidth={1.5} />
            <div className="flex-1 min-w-0">
              <div className="text-[10px] uppercase tracking-wide text-brand">Best re-route</div>
              <div className="font-serif text-2xl font-bold tracking-tight leading-none mt-0.5">
                {data.recommendations[0].recommended_destination}
              </div>
              {data.recommendations[0].destination_details && (
                <div className="text-[11px] text-ink-700 mt-1">
                  {data.recommendations[0].destination_details.visa_approval_rate}% visa ·{" "}
                  {data.recommendations[0].destination_details.tuition_range}
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="space-y-3">
          {data.recommendations.map((rec) => {
            const d = rec.destination_details;
            const isOpen = openRule === rec.rule_id;
            return (
              <div key={rec.rule_id} className="border border-line rounded-md overflow-hidden" data-testid={`reroute-card-${rec.recommended_destination}`}>
                <button
                  onClick={() => setOpenRule(isOpen ? null : rec.rule_id)}
                  className={`w-full text-left px-4 py-3 flex items-center justify-between transition-colors ${isOpen ? "bg-brand/5" : "bg-white hover:bg-surface-alt"}`}
                >
                  <div className="flex items-center gap-3">
                    <div>
                      <div className="font-medium">{rec.recommended_destination}</div>
                      {d && (
                        <div className="text-xs text-ink-500 mt-0.5">
                          {d.visa_approval_rate}% visa approval · {d.tuition_range}
                        </div>
                      )}
                    </div>
                  </div>
                  <span className="text-xs text-brand">{isOpen ? "−" : "+"}</span>
                </button>

                {isOpen && (
                  <div className="px-5 py-5 border-t border-line bg-canvas/40 space-y-5">
                    {d ? (
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                        <div><div className="text-[10px] uppercase tracking-wide text-ink-500">Visa approval</div><div className="font-serif text-xl">{d.visa_approval_rate}%</div></div>
                        <div><div className="text-[10px] uppercase tracking-wide text-ink-500">Tuition</div><div className="text-sm font-medium">{d.tuition_range}</div></div>
                        <div><div className="text-[10px] uppercase tracking-wide text-ink-500">PSW</div><div className="text-sm font-medium">{d.post_study_work}</div></div>
                        <div><div className="text-[10px] uppercase tracking-wide text-ink-500">Intakes</div><div className="text-sm font-medium">{(d.intake_months || []).join(", ")}</div></div>
                      </div>
                    ) : (
                      <div className="text-xs text-destructive">Destination details missing — ask admin to add {rec.recommended_destination} to destinations.</div>
                    )}

                    {rec.reasoning && (
                      <div>
                        <div className="text-[10px] uppercase tracking-wide text-ink-500 mb-1">Why this student fits</div>
                        <p className="text-sm text-ink-900 leading-relaxed">{rec.reasoning}</p>
                      </div>
                    )}

                    {rec.university_shortlist.length > 0 && (
                      <div data-testid={`shortlist-${rec.recommended_destination}`}>
                        <div className="text-[10px] uppercase tracking-wide text-ink-500 mb-2 flex items-center gap-1.5">
                          <GraduationCap className="w-3 h-3" /> Curated shortlist ({rec.university_shortlist.length})
                        </div>
                        <div className="space-y-1.5">
                          {rec.university_shortlist.map((u) => (
                            <div key={u.id} className="text-sm border-l-2 border-brand-ai pl-3">
                              <div className="font-medium">{u.university_name}</div>
                              <div className="text-xs text-ink-500">{u.program_type} · deadline {u.intake_deadline || "TBC"}</div>
                              {u.india_acceptance_notes && <div className="text-xs text-ink-700 mt-0.5">{u.india_acceptance_notes}</div>}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {rec.objection_scripts.length > 0 && (
                      <div data-testid={`scripts-${rec.recommended_destination}`}>
                        <div className="text-[10px] uppercase tracking-wide text-ink-500 mb-2">Objection-handling scripts</div>
                        <div className="space-y-2">
                          {rec.objection_scripts.map((s, i) => (
                            <div key={i} className="bg-white border border-line rounded-md p-3">
                              <div className="text-xs font-semibold text-ink-900 mb-1">{s.objection}</div>
                              <div className="text-xs text-ink-700">{s.response}</div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="border-t border-line pt-4">
                      <div className="text-[10px] uppercase tracking-wide text-ink-500 mb-2">Generate re-engagement message</div>
                      <div className="flex gap-2">
                        <button
                          onClick={() => draftMessage(rec.rule_id, "whatsapp")}
                          disabled={drafting.ruleId === rec.rule_id}
                          className="btn-ai"
                          data-testid={`draft-whatsapp-${rec.recommended_destination}`}
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          {drafting.ruleId === rec.rule_id && drafting.channel === "whatsapp" ? "Drafting…" : <><MessageCircle className="w-3.5 h-3.5" /> WhatsApp</>}
                        </button>
                        <button
                          onClick={() => draftMessage(rec.rule_id, "email")}
                          disabled={drafting.ruleId === rec.rule_id}
                          className="btn-ai"
                          data-testid={`draft-email-${rec.recommended_destination}`}
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          {drafting.ruleId === rec.rule_id && drafting.channel === "email" ? "Drafting…" : <><Mail className="w-3.5 h-3.5" /> Email</>}
                        </button>
                      </div>

                      {drafts[rec.rule_id]?.whatsapp && (
                        <div className="mt-3 bg-white border border-line rounded-md p-3" data-testid={`whatsapp-output-${rec.recommended_destination}`}>
                          <div className="flex justify-between items-center mb-2">
                            <div className="text-[10px] uppercase tracking-wide text-ink-500">WhatsApp draft · {rec.recommended_destination}</div>
                            <button onClick={() => copy(drafts[rec.rule_id].whatsapp.message, `wa-${rec.rule_id}`)} className="text-xs text-ink-700 hover:text-brand flex items-center gap-1">
                              {copied === `wa-${rec.rule_id}` ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />} Copy
                            </button>
                          </div>
                          <pre className="whitespace-pre-wrap text-sm text-ink-900 font-sans leading-relaxed">{drafts[rec.rule_id].whatsapp.message}</pre>
                        </div>
                      )}
                      {drafts[rec.rule_id]?.email && (
                        <div className="mt-3 bg-white border border-line rounded-md p-3" data-testid={`email-output-${rec.recommended_destination}`}>
                          <div className="flex justify-between items-center mb-2">
                            <div className="text-[10px] uppercase tracking-wide text-ink-500">Email draft · {rec.recommended_destination}</div>
                            <button onClick={() => copy(drafts[rec.rule_id].email.message, `em-${rec.rule_id}`)} className="text-xs text-ink-700 hover:text-brand flex items-center gap-1">
                              {copied === `em-${rec.rule_id}` ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />} Copy
                            </button>
                          </div>
                          <pre className="whitespace-pre-wrap text-sm text-ink-900 font-sans leading-relaxed">{drafts[rec.rule_id].email.message}</pre>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
