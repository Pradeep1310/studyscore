import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import Layout from "../components/Layout";
import api from "../lib/api";
import { toast } from "sonner";
import {
  CheckCircle2, XCircle, Loader2, CreditCard, Sparkles, TrendingUp, Info,
} from "lucide-react";

const PLAN_ACCENT = {
  free:  { bg: "#F4F7FD", color: "#5B6B7F", icon: Info },
  pro:   { bg: "#E2F3E9", color: "#177245", icon: Sparkles },
  scale: { bg: "#FEF3D8", color: "#9A6206", icon: TrendingUp },
};

const HIGHLIGHTS = {
  free: [
    "Up to 50 students",
    "2 counsellors",
    "Manual outreach only",
    "25 AI credits / month",
    "30-day audit log retention",
  ],
  pro: [
    "Up to 500 students",
    "10 counsellors",
    "Google Ads auto-sync (dormant retargeting)",
    "500 AI credits / month",
    "1-year audit log retention",
  ],
  scale: [
    "Unlimited students",
    "Unlimited counsellors",
    "Google + Meta Ads auto-sync",
    "Unlimited AI credits",
    "3-year audit log retention",
    "Priority support (SLA response < 4h)",
  ],
};


export default function Billing() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busyPlan, setBusyPlan] = useState(null);
  const [params, setParams] = useSearchParams();

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/billing/plans");
      setData(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not load plans");
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, []);

  useEffect(() => {
    const flag = params.get("checkout");
    if (!flag) return;
    if (flag === "success") {
      const sid = params.get("session_id");
      toast.success("Payment received — confirming your plan…");
      if (sid) reconcile(sid);
    } else if (flag === "cancel") {
      toast.info("Checkout cancelled — you can retry anytime.");
    }
    params.delete("checkout"); params.delete("session_id");
    setParams(params, { replace: true });
  }, []);

  const reconcile = async (sessionId, attempt = 0) => {
    // Poll payments/status until webhook (or inline reconciliation) marks it paid.
    try {
      const { data: s } = await api.get(`/payments/status/${sessionId}`);
      if (s.payment_status === "paid") {
        toast.success(`Welcome to ${(s.target_plan || "your new plan").toString().toUpperCase()}!`);
        load();
        return;
      }
      if (attempt >= 10) {
        toast.info("Still confirming with Stripe — refresh in a minute if the plan hasn't updated.");
        load();
        return;
      }
      setTimeout(() => reconcile(sessionId, attempt + 1), 2000);
    } catch {
      // silent — will resolve on next load
    }
  };

  const startCheckout = async (plan) => {
    if (!plan.stripe_lookup_key) return;
    setBusyPlan(plan.plan);
    try {
      const { data } = await api.post("/billing/checkout", {
        lookup_key: plan.stripe_lookup_key,
        origin_url: window.location.origin,
      });
      window.location.href = data.checkout_url;
    } catch (e) {
      const detail = e?.response?.data?.detail;
      let msg = "Could not start checkout";
      if (typeof detail === "string") msg = detail;
      else if (detail?.message) msg = detail.message;
      toast.error(msg);
      setBusyPlan(null);
    }
  };

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl space-y-8">
        <div>
          <div className="label-eyebrow mb-2">Settings · Billing</div>
          <h1 className="font-serif text-4xl sm:text-5xl">Plans &amp; billing</h1>
          <p className="text-base text-ink-500 mt-3 max-w-2xl">
            Simple monthly pricing in Indian Rupees. Cancel anytime — student data and audit logs are retained per plan.
          </p>
        </div>

        {loading ? (
          <div className="text-sm text-ink-500 py-10 flex items-center gap-2" data-testid="billing-loading">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading plans…
          </div>
        ) : !data ? (
          <div className="text-sm text-ink-500 py-10">Could not load plans.</div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6" data-testid="plans-grid">
            {data.plans.map((p) => {
              const accent = PLAN_ACCENT[p.plan] || PLAN_ACCENT.free;
              const Icon = accent.icon;
              const isCurrent = p.is_current;
              const isFree = p.plan === "free";
              return (
                <div
                  key={p.plan}
                  data-testid={`plan-card-${p.plan}`}
                  className={`bg-white border rounded-md overflow-hidden transition-all ${
                    isCurrent ? "border-brand shadow-lg" : "border-line hover:border-brand/50"
                  }`}
                >
                  <div className="px-6 py-5 border-b border-line flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div
                        className="w-10 h-10 rounded-md flex items-center justify-center flex-shrink-0"
                        style={{ background: accent.bg }}
                      >
                        <Icon className="w-5 h-5" strokeWidth={1.5} style={{ color: accent.color }} />
                      </div>
                      <div>
                        <div className="label-eyebrow mb-1">{p.plan === "scale" ? "Best for large agencies" : p.plan === "pro" ? "Recommended" : "Getting started"}</div>
                        <h3 className="font-serif text-2xl leading-tight">{p.label}</h3>
                      </div>
                    </div>
                    {isCurrent && (
                      <span
                        data-testid={`plan-current-badge-${p.plan}`}
                        className="seg-pill flex-shrink-0"
                        style={{ background: "#E2F3E9", color: "#177245" }}
                      >
                        Current
                      </span>
                    )}
                  </div>

                  <div className="p-6">
                    <div className="flex items-baseline gap-1 mb-5">
                      <span className="font-serif text-4xl text-ink-900">
                        {p.price_inr_monthly === 0 ? "₹0" : `₹${p.price_inr_monthly.toLocaleString("en-IN")}`}
                      </span>
                      <span className="text-sm text-ink-500">/ month</span>
                    </div>

                    <ul className="space-y-2 mb-6">
                      {(HIGHLIGHTS[p.plan] || []).map((h) => (
                        <li key={h} className="flex items-start gap-2 text-sm text-ink-900">
                          <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5" strokeWidth={1.5} style={{ color: accent.color }} />
                          <span>{h}</span>
                        </li>
                      ))}
                    </ul>

                    {isFree ? (
                      <button
                        disabled
                        data-testid={`plan-cta-${p.plan}`}
                        className="w-full text-sm py-2.5 px-4 rounded-md border border-line text-ink-500 cursor-not-allowed"
                      >
                        Default at signup
                      </button>
                    ) : isCurrent ? (
                      <button
                        disabled
                        data-testid={`plan-cta-${p.plan}`}
                        className="w-full text-sm py-2.5 px-4 rounded-md border border-brand/30 bg-brand/5 text-brand cursor-not-allowed flex items-center justify-center gap-2"
                      >
                        <CheckCircle2 className="w-4 h-4" strokeWidth={1.5} /> Your active plan
                      </button>
                    ) : (
                      <button
                        onClick={() => startCheckout(p)}
                        disabled={busyPlan === p.plan}
                        data-testid={`plan-cta-${p.plan}`}
                        className="w-full text-sm py-2.5 px-4 rounded-md bg-brand text-white hover:bg-brand/90 transition-colors flex items-center justify-center gap-2 disabled:opacity-60"
                      >
                        {busyPlan === p.plan ? (
                          <><Loader2 className="w-4 h-4 animate-spin" /> Starting checkout…</>
                        ) : (
                          <><CreditCard className="w-4 h-4" strokeWidth={1.5} /> Upgrade to {p.label}</>
                        )}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="bg-canvas border border-line rounded-md p-6" data-testid="billing-footnote">
          <div className="flex items-start gap-3">
            <XCircle className="w-4 h-4 text-ink-500 flex-shrink-0 mt-0.5" strokeWidth={1.5} />
            <div className="text-xs text-ink-700 leading-relaxed">
              <strong className="text-ink-900">Test-mode notice:</strong> This workspace is on a claimable Stripe sandbox.
              Use test card <code className="bg-white px-1.5 py-0.5 rounded-md border border-line font-mono">4242 4242 4242 4242</code>
              with any future expiry and any CVC. No real money moves. Claim the sandbox to activate live billing.
            </div>
          </div>
        </div>
      </div>
    </Layout>
  );
}
