import { useEffect, useState } from "react";
import Layout from "../components/Layout";
import api from "../lib/api";
import { toast } from "sonner";
import {
  IndianRupee, TrendingUp, TrendingDown, Users, Repeat, AlertTriangle,
  RefreshCw, ArrowUpRight, ArrowDownRight, Clock, CheckCircle2, XCircle, Loader2,
} from "lucide-react";


const STATUS_STYLES = {
  active:    { bg: "#E2F3E9", color: "#177245", icon: CheckCircle2, label: "Active" },
  trialing:  { bg: "#FEF3D8", color: "#9A6206", icon: Clock, label: "Trialing" },
  past_due:  { bg: "#FDECEA", color: "#B3261E", icon: AlertTriangle, label: "Past due" },
  canceled:  { bg: "#F4F7FD", color: "#5B6B7F", icon: XCircle, label: "Canceled" },
  null:      { bg: "#F4F7FD", color: "#5B6B7F", icon: XCircle, label: "Free" },
  undefined: { bg: "#F4F7FD", color: "#5B6B7F", icon: XCircle, label: "Free" },
};


const PLAN_STYLES = {
  free:  { bg: "#F4F7FD", color: "#5B6B7F" },
  pro:   { bg: "#E2F3E9", color: "#177245" },
  scale: { bg: "#FEF3D8", color: "#9A6206" },
};


function fmtInr(paise) {
  if (paise === null || paise === undefined) return "—";
  return "₹" + Number(paise).toLocaleString("en-IN");
}

function fmtDate(iso) {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleDateString(); } catch { return "—"; }
}


function KpiCard({ label, value, sublabel, icon: Icon, tone = "neutral", testid }) {
  const toneMap = {
    neutral: { bg: "#F4F7FD", color: "#5B6B7F" },
    positive: { bg: "#E2F3E9", color: "#177245" },
    negative: { bg: "#FDECEA", color: "#B3261E" },
    accent: { bg: "#FEF3D8", color: "#9A6206" },
  };
  const t = toneMap[tone];
  return (
    <div className="bg-white border border-line rounded-md p-6" data-testid={testid}>
      <div className="flex items-center justify-between mb-3">
        <div className="label-eyebrow">{label}</div>
        <div className="w-8 h-8 rounded-md flex items-center justify-center" style={{ background: t.bg }}>
          <Icon className="w-4 h-4" strokeWidth={1.5} style={{ color: t.color }} />
        </div>
      </div>
      <div className="font-serif text-4xl font-bold tracking-tight leading-tight">{value}</div>
      {sublabel && <div className="text-xs text-ink-500 mt-2">{sublabel}</div>}
    </div>
  );
}


export default function SuperAdminBilling() {
  const [mrr, setMrr] = useState(null);
  const [table, setTable] = useState(null);
  const [txns, setTxns] = useState(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [planFilter, setPlanFilter] = useState("");
  const [page, setPage] = useState(1);

  const load = async () => {
    setLoading(true);
    try {
      const q = new URLSearchParams({ page: String(page), per_page: "25" });
      if (planFilter) q.set("plan", planFilter);
      if (statusFilter) q.set("status", statusFilter);
      const [m, t, r] = await Promise.all([
        api.get("/admin/billing/mrr"),
        api.get(`/admin/billing/tenants?${q}`),
        api.get("/admin/billing/recent-transactions?limit=10"),
      ]);
      setMrr(m.data);
      setTable(t.data);
      setTxns(r.data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not load billing metrics");
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [page, statusFilter, planFilter]);

  const syncFromStripe = async () => {
    if (!window.confirm("Reconcile every tenant's billing state against Stripe? Safe to run — it only reads from Stripe.")) return;
    setSyncing(true);
    try {
      const { data } = await api.post("/admin/billing/sync-from-stripe");
      const errCount = (data.errors || []).length;
      toast.success(`Reconciled ${data.updated} tenants${errCount ? ` (${errCount} errors)` : ""}`);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Sync failed");
    } finally { setSyncing(false); }
  };

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between mb-8">
          <div>
            <div className="label-eyebrow mb-3">Platform · Super Admin</div>
            <h1 className="font-serif text-4xl sm:text-5xl font-bold tracking-tight mb-2">Revenue &amp; billing</h1>
            <p className="text-ink-700 max-w-2xl">
              MRR, subscriber counts, and per-tenant billing status. Data reflects the latest Stripe webhook — use <em>Reconcile from Stripe</em> if you suspect drift.
            </p>
          </div>
          <button
            onClick={syncFromStripe}
            disabled={syncing}
            data-testid="reconcile-stripe-btn"
            className="btn-secondary flex items-center gap-2 flex-shrink-0 self-start"
          >
            {syncing ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" strokeWidth={1.5} />}
            Reconcile from Stripe
          </button>
        </div>

        {loading && !mrr ? (
          <div className="text-sm text-ink-500 py-10 flex items-center gap-2" data-testid="billing-loading">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading…
          </div>
        ) : (
          <>
            {/* --- KPI row --- */}
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6" data-testid="mrr-kpis">
              <KpiCard
                testid="kpi-mrr"
                label="MRR"
                value={fmtInr(mrr?.mrr_inr)}
                sublabel={`ARR ${fmtInr(mrr?.arr_inr)}`}
                icon={IndianRupee}
                tone="accent"
              />
              <KpiCard
                testid="kpi-active-subs"
                label="Active subscribers"
                value={mrr?.subscribers?.active_total ?? "—"}
                sublabel={`Pro ${mrr?.subscribers?.by_plan?.pro || 0} · Scale ${mrr?.subscribers?.by_plan?.scale || 0}`}
                icon={Users}
                tone="positive"
              />
              <KpiCard
                testid="kpi-net-mrr"
                label="Net new MRR · 30d"
                value={fmtInr(mrr?.movement_30d?.net_mrr_inr)}
                sublabel={`+${fmtInr(mrr?.movement_30d?.new_mrr_inr)} / −${fmtInr(mrr?.movement_30d?.churned_mrr_inr)}`}
                icon={(mrr?.movement_30d?.net_mrr_inr || 0) >= 0 ? TrendingUp : TrendingDown}
                tone={(mrr?.movement_30d?.net_mrr_inr || 0) >= 0 ? "positive" : "negative"}
              />
              <KpiCard
                testid="kpi-churn"
                label="Churn · 30d"
                value={`${mrr?.movement_30d?.churn_rate_pct ?? 0}%`}
                sublabel={`${mrr?.movement_30d?.canceled_count || 0} canceled · ${mrr?.subscribers?.past_due || 0} past due`}
                icon={Repeat}
                tone={(mrr?.movement_30d?.canceled_count || 0) > 0 ? "negative" : "neutral"}
              />
            </div>

            {/* --- MRR-by-plan strip + trialing + free --- */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
              <div className="bg-white border border-line rounded-md p-5" data-testid="mrr-by-plan">
                <div className="label-eyebrow mb-3">MRR by plan</div>
                {["pro", "scale"].map((p) => (
                  <div key={p} className="flex items-center justify-between mb-2 last:mb-0">
                    <div className="flex items-center gap-2">
                      <span className="seg-pill" style={{ background: PLAN_STYLES[p].bg, color: PLAN_STYLES[p].color }}>
                        {p.toUpperCase()}
                      </span>
                      <span className="text-xs text-ink-500">{mrr?.subscribers?.by_plan?.[p] || 0} subs</span>
                    </div>
                    <div className="font-mono text-sm">{fmtInr(mrr?.mrr_by_plan?.[p] || 0)}</div>
                  </div>
                ))}
              </div>
              <div className="bg-white border border-line rounded-md p-5" data-testid="pipeline-stats">
                <div className="label-eyebrow mb-3">Pipeline health</div>
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm">Trialing</span>
                  <span className="font-mono text-sm">{mrr?.subscribers?.trialing || 0}</span>
                </div>
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm">Past due</span>
                  <span className="font-mono text-sm" style={{ color: (mrr?.subscribers?.past_due || 0) > 0 ? "#B3261E" : undefined }}>{mrr?.subscribers?.past_due || 0}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-sm">Free tenants</span>
                  <span className="font-mono text-sm text-ink-500">{mrr?.subscribers?.free || 0}</span>
                </div>
              </div>
              <div className="bg-white border border-line rounded-md p-5" data-testid="recent-transactions">
                <div className="label-eyebrow mb-3">Recent transactions</div>
                {(txns?.items || []).slice(0, 5).map((t, idx) => {
                  const paid = t.payment_status === "paid";
                  return (
                    <div key={t.session_id || idx} className="flex items-center justify-between mb-2 last:mb-0 text-xs">
                      <div className="min-w-0 truncate flex-1">
                        <span className="font-medium text-ink-900">{t.tenant_name}</span>
                        <span className="text-ink-500"> · {t.target_plan}</span>
                      </div>
                      <div className="flex items-center gap-1 flex-shrink-0">
                        <span className="font-mono">{fmtInr((t.amount_paise || 0) / 100)}</span>
                        {paid ? (
                          <ArrowUpRight className="w-3 h-3 text-brand" strokeWidth={1.5} />
                        ) : (
                          <ArrowDownRight className="w-3 h-3 text-ink-500" strokeWidth={1.5} />
                        )}
                      </div>
                    </div>
                  );
                })}
                {(!txns?.items || txns.items.length === 0) && (
                  <div className="text-xs text-ink-500">No transactions yet.</div>
                )}
              </div>
            </div>

            {/* --- Per-tenant billing table --- */}
            <div className="bg-white border border-line rounded-md overflow-x-auto" data-testid="tenants-billing-table">
              <div className="flex items-center justify-between px-6 py-4 border-b border-line gap-3">
                <h3 className="font-serif text-2xl">Tenant billing status</h3>
                <div className="flex items-center gap-2">
                  <select
                    value={planFilter}
                    onChange={(e) => { setPlanFilter(e.target.value); setPage(1); }}
                    data-testid="filter-plan"
                    className="input-flat text-xs w-32"
                  >
                    <option value="">All plans</option>
                    <option value="free">Free</option>
                    <option value="pro">Pro</option>
                    <option value="scale">Scale</option>
                  </select>
                  <select
                    value={statusFilter}
                    onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
                    data-testid="filter-status"
                    className="input-flat text-xs w-36"
                  >
                    <option value="">All statuses</option>
                    <option value="active">Active</option>
                    <option value="trialing">Trialing</option>
                    <option value="past_due">Past due</option>
                    <option value="canceled">Canceled</option>
                  </select>
                </div>
              </div>
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-canvas/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                    <th className="px-5 py-3">Agency</th>
                    <th className="px-5 py-3">Plan</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3 text-right">MRR</th>
                    <th className="px-5 py-3 text-right">Students</th>
                    <th className="px-5 py-3 text-right">Team</th>
                    <th className="px-5 py-3">Renews</th>
                    <th className="px-5 py-3">Stripe ID</th>
                  </tr>
                </thead>
                <tbody>
                  {(table?.items || []).map((r) => {
                    const status = STATUS_STYLES[r.subscription_status ?? "null"] || STATUS_STYLES.null;
                    const StatusIcon = status.icon;
                    const plan = PLAN_STYLES[r.plan] || PLAN_STYLES.free;
                    return (
                      <tr key={r.tenant_id} className="border-t border-line hover:bg-canvas/30" data-testid={`tenant-row-${r.tenant_id}`}>
                        <td className="px-5 py-3">
                          <div className="font-medium text-ink-900">{r.name}</div>
                          <div className="text-xs text-ink-500">{r.slug}</div>
                        </td>
                        <td className="px-5 py-3">
                          <span className="seg-pill" style={{ background: plan.bg, color: plan.color }}>
                            {(r.plan || "free").toUpperCase()}
                          </span>
                        </td>
                        <td className="px-5 py-3">
                          <span className="inline-flex items-center gap-1 seg-pill" style={{ background: status.bg, color: status.color }}>
                            <StatusIcon className="w-3 h-3" strokeWidth={1.5} /> {status.label}
                          </span>
                        </td>
                        <td className="px-5 py-3 text-right font-mono">{fmtInr(r.mrr_inr)}</td>
                        <td className="px-5 py-3 text-right font-mono text-xs">
                          {r.student_count}
                          {r.limits.students < 10 ** 8 && (
                            <span className="text-ink-500"> / {r.limits.students}</span>
                          )}
                        </td>
                        <td className="px-5 py-3 text-right font-mono text-xs">
                          {r.counsellor_count}
                          {r.limits.counsellors < 10 ** 8 && (
                            <span className="text-ink-500"> / {r.limits.counsellors}</span>
                          )}
                        </td>
                        <td className="px-5 py-3 text-xs text-ink-700">{fmtDate(r.current_period_end)}</td>
                        <td className="px-5 py-3 text-xs text-ink-500 font-mono truncate max-w-[120px]" title={r.stripe_customer_id || "—"}>
                          {r.stripe_customer_id ? r.stripe_customer_id.slice(0, 16) + "…" : "—"}
                        </td>
                      </tr>
                    );
                  })}
                  {(!table?.items || table.items.length === 0) && (
                    <tr><td colSpan={8} className="px-5 py-8 text-center text-sm text-ink-500">No tenants match the current filters.</td></tr>
                  )}
                </tbody>
              </table>
              {table && table.pages > 1 && (
                <div className="flex items-center justify-between px-5 py-3 border-t border-line text-xs">
                  <span className="text-ink-500">Page {table.page} of {table.pages} · {table.total} tenants</span>
                  <div className="flex items-center gap-1">
                    <button
                      onClick={() => setPage(Math.max(1, page - 1))}
                      disabled={page <= 1}
                      data-testid="pager-prev"
                      className="px-2 py-1 rounded-md border border-line disabled:opacity-40"
                    >Prev</button>
                    <button
                      onClick={() => setPage(Math.min(table.pages, page + 1))}
                      disabled={page >= table.pages}
                      data-testid="pager-next"
                      className="px-2 py-1 rounded-md border border-line disabled:opacity-40"
                    >Next</button>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </Layout>
  );
}
