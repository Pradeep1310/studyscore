import { Fragment, useEffect, useMemo, useState } from "react";
import Layout from "../components/Layout";
import api from "../lib/api";
import { toast } from "sonner";
import {
  AlertTriangle, Building2, Clock, FileText, Landmark, Loader2,
  Percent, Plus, RefreshCw, Scale, Wallet, X,
} from "lucide-react";

/* ------------------------------------------------------------------ helpers */

// Lists return either a plain array or { items, total, limit, offset, has_more }
// (the latter when ?limit= is passed). Normalize both shapes.
function normalizeList(data) {
  if (Array.isArray(data)) return { items: data, total: data.length, has_more: false };
  if (data && Array.isArray(data.items)) {
    return {
      items: data.items,
      total: typeof data.total === "number" ? data.total : data.items.length,
      has_more: Boolean(data.has_more),
    };
  }
  return { items: [], total: 0, has_more: false };
}

function errMsg(err, fallback) {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail.map((d) => d?.msg || d?.message).filter(Boolean);
    if (msgs.length) return msgs.join("; ");
  }
  if (detail && typeof detail === "object") {
    if (detail.message) return detail.message;
    if (detail.code) return String(detail.code).replace(/_/g, " ");
  }
  if (err?.response?.status) return `${fallback} (HTTP ${err.response.status})`;
  return fallback;
}

// Money fields arrive either as a bare number or as { amount, currency }.
const amountOf = (v) => {
  if (v == null) return 0;
  if (typeof v === "object") return Number(v.amount) || 0;
  return Number(v) || 0;
};
const currencyOf = (v, fallback) =>
  (v && typeof v === "object" && v.currency) || fallback || "";

function money(value, currency) {
  const amt = amountOf(value);
  const cur = currencyOf(value, currency);
  if (!cur) return amt.toLocaleString("en-IN", { maximumFractionDigits: 2 });
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency", currency: cur, maximumFractionDigits: 2,
    }).format(amt);
  } catch {
    return `${cur} ${amt.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  }
}

const labelize = (s) =>
  s == null || s === "" ? "—" : String(s).replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

const fmtDate = (v) => {
  if (!v) return "—";
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? String(v) : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
};

const shortId = (id) => (id ? String(id).slice(0, 8) : "—");

// Drop empty optional fields so backend validation doesn't choke on ""/null.
function clean(obj) {
  const out = {};
  Object.entries(obj).forEach(([k, v]) => {
    if (v === "" || v == null) return;
    out[k] = v;
  });
  return out;
}
const numOrUndef = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? undefined : Number(v));

const PARTNER_TYPES = ["aggregator", "master_agent", "pathway", "institution_direct"];
const RATE_TYPES = ["percentage", "flat_amount"];
const COMMISSION_BASES = [
  "first_year_tuition", "full_program_tuition", "net_tuition_after_scholarship",
  "gross_tuition_before_scholarship", "per_semester_tuition", "capped_amount",
];
const TAX_TREATMENTS = ["zero_rated_export", "gst_10_au", "gst_18_in", "vat", "none"];
const CLAIM_CHAINS = ["direct", "master_agent", "aggregator", "pathway"];
const PROGRESS_STAGES = ["offer", "enrolled", "census_passed", "census_passed_2", "completed"];
const DEDUCTION_CATEGORIES = [
  "withholding_tax", "bank_charges", "fx_variance", "aggregator_service_fee",
  "offset_against_clawback", "tax_gst_vat", "unexplained",
];
const CURRENCIES = ["AUD", "GBP", "USD", "CAD", "EUR", "NZD", "INR"];
const TERMINAL_CLAIM_STATUSES = ["paid", "settled", "written_off", "void", "voided", "cancelled", "closed"];

const TABS = [
  { key: "overview", label: "Overview", icon: Wallet },
  { key: "partners", label: "Partners", icon: Building2 },
  { key: "rate-cards", label: "Rate Cards", icon: Percent },
  { key: "cases", label: "Cases", icon: FileText },
  { key: "claims", label: "Claims", icon: Scale },
  { key: "remittances", label: "Remittances", icon: Landmark },
];

function StatusPill({ status }) {
  const s = String(status || "").toLowerCase();
  let style = { background: "#E8E6E2", color: "#605C56" };
  if (["paid", "settled", "received", "completed", "active", "enrolled", "census_passed", "census_passed_2"].includes(s))
    style = { background: "#DCE7E2", color: "#3C5A4F" };
  else if (["overdue", "disputed", "rate_missing", "rejected"].includes(s))
    style = { background: "#FCE3DC", color: "#A8351E" };
  else if (["claimed", "partially_paid", "offer", "pending", "awaiting_payment", "in_progress"].includes(s))
    style = { background: "#FBE8D2", color: "#8A4E18" };
  return <span className="seg-pill" style={style}>{labelize(status)}</span>;
}

function Field({ label, children, hint }) {
  return (
    <div>
      <label className="text-sm font-medium">{label}</label>
      <div className="mt-1">{children}</div>
      {hint && <p className="text-xs text-ink-500 mt-1">{hint}</p>}
    </div>
  );
}

function Select({ value, onChange, options, testid, required, placeholder }) {
  return (
    <select className="input-flat" value={value} onChange={onChange} data-testid={testid} required={required}>
      {placeholder != null && <option value="">{placeholder}</option>}
      {options.map((o) => {
        const v = typeof o === "string" ? o : o.value;
        const l = typeof o === "string" ? labelize(o) : o.label;
        return <option key={v} value={v}>{l}</option>;
      })}
    </select>
  );
}

function Panel({ title, onClose, children, testid, onSubmit }) {
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (onSubmit) onSubmit(); }} className="card-flat p-6 mb-6" data-testid={testid}>
      <div className="flex items-center justify-between mb-5">
        <h3 className="font-serif text-2xl">{title}</h3>
        <button type="button" onClick={onClose} className="text-ink-500 hover:text-ink-900" data-testid={`${testid}-close`} aria-label="Close form">
          <X className="w-5 h-5" />
        </button>
      </div>
      {children}
    </form>
  );
}

function EmptyRow({ colSpan, children }) {
  return (
    <tr><td colSpan={colSpan} className="px-5 py-10 text-center text-ink-500">{children}</td></tr>
  );
}

function TableShell({ testid, head, children, note }) {
  return (
    <div>
      <div className="card-flat overflow-x-auto">
        <table className="w-full text-sm min-w-[760px]" data-testid={testid}>
          <thead>
            <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
              {head.map((h) => <th key={h} className="px-5 py-3 font-semibold">{h}</th>)}
            </tr>
          </thead>
          <tbody>{children}</tbody>
        </table>
      </div>
      {note && <p className="text-xs text-ink-500 mt-2">{note}</p>}
    </div>
  );
}

const trCls = "border-t border-line hover:bg-canvas/60 transition-colors";
const tdCls = "px-5 py-3.5 align-top";

/* -------------------------------------------------------------------- page */

export default function Commission() {
  const [tab, setTab] = useState("overview");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // key of in-flight mutation

  const [overview, setOverview] = useState(null); // null => endpoint absent/failed, use fallback
  const [partners, setPartners] = useState([]);
  const [rateCards, setRateCards] = useState([]);
  const [cases, setCases] = useState([]);
  const [claims, setClaims] = useState([]);
  const [remittances, setRemittances] = useState([]);
  const [students, setStudents] = useState([]);
  const [totals, setTotals] = useState({});

  const [openForm, setOpenForm] = useState(null); // partners | rate-cards | cases | remittances
  const [claimStatusFilter, setClaimStatusFilter] = useState("");
  const [progressStage, setProgressStage] = useState({}); // caseId -> stage
  const [claimAction, setClaimAction] = useState(null); // { id, kind: delay|write-off|void }
  const [claimActionForm, setClaimActionForm] = useState({ delay_reason: "", note: "", reason: "" });
  const [allocateFor, setAllocateFor] = useState(null); // remittance id
  const [allocateForm, setAllocateForm] = useState({
    claim_id: "", line_type: "commission", gross_amount: "",
    deduction_category: "", deduction_amount: "", deduction_note: "",
  });

  const [partnerForm, setPartnerForm] = useState({ name: "", type: "aggregator", net_days: 30, anchor: "claim_raised" });
  const [rateForm, setRateForm] = useState({
    partner_id: "", university_id: "", university_name: "", program_level: "", intake: "",
    rate_type: "percentage", rate_value: "", currency: "AUD",
    commission_base: "first_year_tuition", base_cap_amount: "", commission_cap_amount: "",
    tax_treatment: "zero_rated_export", tax_rate_override: "",
  });
  const [caseForm, setCaseForm] = useState({
    student_id: "", university_id: "", university_name: "", program_type: "",
    program_level: "", intake: "", payer_partner_id: "", claim_chain: "direct",
    fee_amount: "", fee_currency: "AUD",
  });
  const [remittanceForm, setRemittanceForm] = useState({
    partner_id: "", received_amount: "", received_currency: "AUD", remittance_reference: "",
  });

  const loadAll = async (initial = false) => {
    if (initial) setLoading(true); else setRefreshing(true);
    const list = (url) => api.get(url, { params: { limit: 200, offset: 0 } }).then((r) => normalizeList(r.data));
    const [ov, pa, rc, ca, cl, re, st] = await Promise.allSettled([
      api.get("/commission/overview").then((r) => r.data),
      list("/commission/partners"),
      list("/commission/rate-cards"),
      list("/commission/cases"),
      list("/commission/claims"),
      list("/commission/remittances"),
      api.get("/students", { params: { limit: 200 } }).then((r) => normalizeList(r.data)),
    ]);

    // Overview is best-effort: if it is missing we compute the same numbers
    // from the lists below, so its failure is not an error state.
    setOverview(ov.status === "fulfilled" && ov.value && typeof ov.value === "object" ? ov.value : null);

    const setters = [
      [pa, setPartners, "partners"], [rc, setRateCards, "rateCards"], [ca, setCases, "cases"],
      [cl, setClaims, "claims"], [re, setRemittances, "remittances"], [st, setStudents, "students"],
    ];
    const nextTotals = {};
    let firstError = null;
    setters.forEach(([res, setter, key]) => {
      if (res.status === "fulfilled") {
        setter(res.value.items);
        nextTotals[key] = res.value;
      } else if (key !== "students" && !firstError) {
        firstError = errMsg(res.reason, "Could not load commission data");
      }
    });
    setTotals(nextTotals);
    setError(firstError);
    setLoading(false);
    setRefreshing(false);
  };

  useEffect(() => { loadAll(true); /* eslint-disable-next-line */ }, []);

  const partnerName = (id) => partners.find((p) => p.id === id)?.name || (id ? shortId(id) : "—");
  const studentName = (id) =>
    students.find((s) => s.id === id)?.full_name || (id ? shortId(id) : "—");

  const mutate = async (key, fn, successMsg) => {
    setBusy(key);
    try {
      const result = await fn();
      if (successMsg) toast.success(successMsg);
      await loadAll(false);
      return result;
    } catch (e) {
      toast.error(errMsg(e, "Something went wrong"));
      return null;
    } finally {
      setBusy(null);
    }
  };

  /* ---------------------------------------------------- derived overview */

  const isOverdueClaim = (c) => {
    const s = String(c.status || "").toLowerCase();
    if (TERMINAL_CLAIM_STATUSES.includes(s)) return false;
    if (s === "overdue") return true;
    return Boolean(c.due_date) && new Date(c.due_date) < new Date() && amountOf(c.outstanding_amount) > 0;
  };
  const isDisputedClaim = (c) =>
    String(c.status || "").toLowerCase() === "disputed" || Boolean(c.dispute_reason);

  const fallbackOverview = useMemo(() => {
    const byCur = {};
    const bucket = (cur) => {
      const k = cur || "—";
      if (!byCur[k]) byCur[k] = { currency: k, expected: 0, claimed: 0, received_net: 0, outstanding: 0, overdue: 0, disputed: 0, count: 0 };
      return byCur[k];
    };
    cases.forEach((c) => {
      const b = bucket(currencyOf(c.expected_commission, c.fee_base?.currency));
      b.expected += amountOf(c.expected_commission);
      b.count += 1;
    });
    claims.forEach((c) => {
      const cur = currencyOf(c.claimed_amount, currencyOf(c.outstanding_amount));
      const b = bucket(cur);
      const claimed = amountOf(c.claimed_amount);
      const received = amountOf(c.amount_received_net);
      const outstanding = c.outstanding_amount != null ? amountOf(c.outstanding_amount) : Math.max(claimed - received, 0);
      b.claimed += claimed;
      b.received_net += received;
      b.outstanding += outstanding;
      if (isOverdueClaim(c)) b.overdue += outstanding;
      if (isDisputedClaim(c)) b.disputed += outstanding || claimed;
    });
    if (claims.length === 0) {
      remittances.forEach((r) => {
        bucket(r.received_currency || currencyOf(r.received_amount)).received_net += amountOf(r.received_amount);
      });
    }
    return {
      by_currency: Object.values(byCur).filter(
        (b) => b.expected || b.claimed || b.received_net || b.outstanding
      ),
      counts: {
        partners: totals.partners?.total ?? partners.length,
        cases: totals.cases?.total ?? cases.length,
        claims: totals.claims?.total ?? claims.length,
        remittances: totals.remittances?.total ?? remittances.length,
        overdue_claims: claims.filter(isOverdueClaim).length,
        disputed_claims: claims.filter(isDisputedClaim).length,
      },
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cases, claims, remittances, partners, totals]);

  const ov = overview && (Array.isArray(overview.by_currency) || overview.counts) ? overview : fallbackOverview;
  const ovCounts = { ...fallbackOverview.counts, ...(ov.counts || {}) };
  const byCurrency = Array.isArray(ov.by_currency) && ov.by_currency.length ? ov.by_currency : fallbackOverview.by_currency;

  const aging = useMemo(() => {
    // Prefer a backend-supplied aging breakdown when present.
    const raw = overview?.aging;
    if (Array.isArray(raw) && raw.length) {
      return raw.map((a) => ({
        label: labelize(a.bucket || a.label || a.range || "—"),
        count: a.count ?? a.claims ?? "—",
        amount: money(a.amount ?? a.outstanding ?? a.total, a.currency),
      }));
    }
    if (raw && typeof raw === "object" && Object.keys(raw).length) {
      return Object.entries(raw).map(([k, v]) => ({
        label: labelize(k),
        count: (v && typeof v === "object" ? v.count : null) ?? "—",
        amount: money(v && typeof v === "object" ? (v.amount ?? v.outstanding ?? v.total) : v, v?.currency),
      }));
    }
    // Otherwise bucket open claims by days past due.
    const buckets = [
      { label: "Not yet due", test: (d) => d <= 0 },
      { label: "1–30 days overdue", test: (d) => d >= 1 && d <= 30 },
      { label: "31–60 days overdue", test: (d) => d >= 31 && d <= 60 },
      { label: "61–90 days overdue", test: (d) => d >= 61 && d <= 90 },
      { label: "90+ days overdue", test: (d) => d > 90 },
    ].map((b) => ({ ...b, count: 0, amounts: {} }));
    claims.forEach((c) => {
      if (TERMINAL_CLAIM_STATUSES.includes(String(c.status || "").toLowerCase())) return;
      if (!c.due_date) return;
      const days = Math.floor((Date.now() - new Date(c.due_date).getTime()) / 86400000);
      const b = buckets.find((x) => x.test(days));
      if (!b) return;
      b.count += 1;
      const cur = currencyOf(c.outstanding_amount, currencyOf(c.claimed_amount)) || "—";
      b.amounts[cur] = (b.amounts[cur] || 0) + amountOf(c.outstanding_amount);
    });
    return buckets.map((b) => ({
      label: b.label,
      count: b.count,
      amount: Object.entries(b.amounts).length
        ? Object.entries(b.amounts).map(([cur, amt]) => money(amt, cur === "—" ? "" : cur)).join(" · ")
        : "—",
    }));
  }, [overview, claims]);

  const overdueClaims = claims.filter(isOverdueClaim);
  const disputedClaims = claims.filter(isDisputedClaim);
  const claimStatuses = useMemo(
    () => [...new Set(claims.map((c) => c.status).filter(Boolean))],
    [claims]
  );
  const visibleClaims = claimStatusFilter
    ? claims.filter((c) => c.status === claimStatusFilter)
    : claims;

  const showingNote = (key, n) =>
    totals[key]?.has_more ? `Showing first ${n} of ${totals[key].total}.` : null;

  /* ------------------------------------------------------------ actions */

  const submitPartner = async () => {
    const ok = await mutate("partner-create", () =>
      api.post("/commission/partners", clean({
        name: partnerForm.name.trim(),
        type: partnerForm.type,
        default_payment_terms: clean({
          net_days: numOrUndef(partnerForm.net_days),
          anchor: partnerForm.anchor.trim(),
        }),
      })), "Partner added");
    if (ok) { setOpenForm(null); setPartnerForm({ name: "", type: "aggregator", net_days: 30, anchor: "claim_raised" }); }
  };

  const submitRateCard = async () => {
    const ok = await mutate("rate-create", () =>
      api.post("/commission/rate-cards", clean({
        partner_id: rateForm.partner_id,
        university_id: rateForm.university_id.trim(),
        university_name: rateForm.university_name.trim(),
        program_level: rateForm.program_level.trim(),
        intake: rateForm.intake.trim(),
        rate_type: rateForm.rate_type,
        rate_value: numOrUndef(rateForm.rate_value),
        currency: rateForm.currency,
        commission_base: rateForm.commission_base,
        base_cap_amount: numOrUndef(rateForm.base_cap_amount),
        commission_cap_amount: numOrUndef(rateForm.commission_cap_amount),
        tax_treatment: rateForm.tax_treatment,
        tax_rate_override: numOrUndef(rateForm.tax_rate_override),
      })), "Rate card added");
    if (ok) setOpenForm(null);
  };

  const submitCase = async () => {
    const ok = await mutate("case-create", () =>
      api.post("/commission/cases", clean({
        student_id: caseForm.student_id,
        university_id: caseForm.university_id.trim(),
        university_name: caseForm.university_name.trim(),
        program_type: caseForm.program_type.trim(),
        program_level: caseForm.program_level.trim(),
        intake: caseForm.intake.trim(),
        payer_partner_id: caseForm.payer_partner_id,
        claim_chain: caseForm.claim_chain,
        fee_base: numOrUndef(caseForm.fee_amount) != null
          ? { amount: Number(caseForm.fee_amount), currency: caseForm.fee_currency }
          : undefined,
      })), "Commission case created");
    if (ok) setOpenForm(null);
  };

  const progressCase = (c) => {
    const stage = progressStage[c.id] || (PROGRESS_STAGES.includes(c.student_journey_stage) ? c.student_journey_stage : "offer");
    return mutate(`progress-${c.id}`,
      () => api.post(`/commission/cases/${c.id}/progress`, { stage }),
      `Case moved to ${labelize(stage)}`);
  };

  const raiseClaim = async (c) => {
    const ok = await mutate(`raise-${c.id}`,
      () => api.post(`/commission/cases/${c.id}/claims`, {}),
      "Claim raised");
    if (ok) setTab("claims");
  };

  const submitClaimAction = async () => {
    if (!claimAction) return;
    const { id, kind } = claimAction;
    let ok = null;
    if (kind === "delay") {
      ok = await mutate(`claim-${id}`, () =>
        api.put(`/commission/claims/${id}/delay-reason`, clean({
          delay_reason: claimActionForm.delay_reason.trim(),
          note: claimActionForm.note.trim(),
        })), "Delay reason saved");
    } else {
      ok = await mutate(`claim-${id}`, () =>
        api.post(`/commission/claims/${id}/${kind}`, { reason: claimActionForm.reason.trim() }),
        kind === "write-off" ? "Claim written off" : "Claim voided");
    }
    if (ok) { setClaimAction(null); setClaimActionForm({ delay_reason: "", note: "", reason: "" }); }
  };

  const submitRemittance = async () => {
    const res = await mutate("remittance-create", async () => {
      const { data } = await api.post("/commission/remittances", clean({
        partner_id: remittanceForm.partner_id,
        received_amount: numOrUndef(remittanceForm.received_amount),
        received_currency: remittanceForm.received_currency,
        remittance_reference: remittanceForm.remittance_reference.trim(),
      }));
      return data;
    }, "Remittance recorded");
    if (res) {
      setOpenForm(null);
      setRemittanceForm({ partner_id: "", received_amount: "", received_currency: "AUD", remittance_reference: "" });
      if (res.id) setAllocateFor(res.id); // go straight to allocating it
    }
  };

  const submitAllocate = async (remittanceId) => {
    const deductions = allocateForm.deduction_category && numOrUndef(allocateForm.deduction_amount) != null
      ? [clean({
          category: allocateForm.deduction_category,
          amount: Number(allocateForm.deduction_amount),
          note: allocateForm.deduction_note.trim(),
        })]
      : [];
    const ok = await mutate(`allocate-${remittanceId}`, () =>
      api.post(`/commission/remittances/${remittanceId}/lines`, {
        lines: [clean({
          claim_id: allocateForm.claim_id,
          line_type: allocateForm.line_type.trim() || "commission",
          gross_amount: numOrUndef(allocateForm.gross_amount),
          deductions,
        })],
      }), "Remittance line allocated");
    if (ok) {
      setAllocateFor(null);
      setAllocateForm({ claim_id: "", line_type: "commission", gross_amount: "", deduction_category: "", deduction_amount: "", deduction_note: "" });
    }
  };

  /* -------------------------------------------------------------- render */

  const createButton = (key, label) => (
    <button
      className="btn-primary flex items-center gap-2"
      data-testid={`commission-new-${key}`}
      onClick={() => setOpenForm(openForm === key ? null : key)}
    >
      <Plus className="w-4 h-4" /> {label}
    </button>
  );

  const submitRow = (key, label, disabled) => (
    <div className="flex justify-end gap-2 mt-6">
      <button type="button" className="btn-secondary" onClick={() => setOpenForm(null)}>Cancel</button>
      <button
        type="submit" className="btn-primary flex items-center gap-2"
        data-testid={`commission-submit-${key}`}
        disabled={busy === key || disabled}
      >
        {busy === key && <Loader2 className="w-4 h-4 animate-spin" />} {label}
      </button>
    </div>
  );

  const partnerOptions = partners.map((p) => ({ value: p.id, label: p.name || shortId(p.id) }));

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl" data-testid="commission-page">
        <div className="flex flex-wrap items-end justify-between gap-4 mb-8">
          <div>
            <div className="label-eyebrow mb-2">Money</div>
            <h1 className="font-serif text-4xl sm:text-5xl">Commission</h1>
            <p className="text-base text-ink-500 mt-3 max-w-2xl">
              What partners owe you, what you have claimed, and what has actually landed — per currency, no blended totals.
            </p>
          </div>
          <button
            className="btn-secondary flex items-center gap-2"
            data-testid="commission-refresh"
            onClick={() => loadAll(false)}
            disabled={refreshing || loading}
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`} /> Refresh
          </button>
        </div>

        <div className="flex flex-wrap gap-2 mb-6" data-testid="commission-tabs">
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = tab === t.key;
            return (
              <button
                key={t.key}
                data-testid={`commission-tab-${t.key}`}
                onClick={() => setTab(t.key)}
                className={`px-3.5 py-2 rounded-sm text-sm font-medium border flex items-center gap-2 transition-colors ${
                  active ? "border-brand bg-brand/10 text-brand" : "border-line text-ink-700 hover:bg-surface-alt"
                }`}
              >
                <Icon className="w-4 h-4" strokeWidth={1.5} /> {t.label}
              </button>
            );
          })}
        </div>

        {error && (
          <div className="card-flat border-brand/40 p-4 mb-6 flex items-start gap-3" data-testid="commission-error">
            <AlertTriangle className="w-4 h-4 text-brand flex-shrink-0 mt-0.5" />
            <div className="text-sm text-ink-700">
              {error}. Showing whatever loaded successfully.
              <button className="text-brand font-medium ml-2 hover:underline" data-testid="commission-error-retry" onClick={() => loadAll(false)}>
                Retry
              </button>
            </div>
          </div>
        )}

        {loading ? (
          <div className="text-sm text-ink-500 py-10 flex items-center gap-2" data-testid="commission-loading">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading commission ledger…
          </div>
        ) : (
          <>
            {/* -------------------------------------------------- Overview */}
            {tab === "overview" && (
              <div data-testid="commission-overview">
                <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4 mb-6">
                  {[
                    ["Partners", ovCounts.partners, "partners"],
                    ["Cases", ovCounts.cases, "cases"],
                    ["Claims", ovCounts.claims, "claims"],
                    ["Remittances", ovCounts.remittances, "remittances"],
                    ["Overdue claims", ovCounts.overdue_claims, "claims"],
                    ["Disputed claims", ovCounts.disputed_claims, "claims"],
                  ].map(([label, value, go]) => (
                    <button
                      key={label}
                      data-testid={`commission-kpi-${label.toLowerCase().replace(/\s+/g, "-")}`}
                      onClick={() => setTab(go)}
                      className="card-flat p-5 text-left hover:border-brand/50 transition-colors"
                    >
                      <div className="label-eyebrow mb-2">{label}</div>
                      <div className="font-serif text-3xl">{value ?? 0}</div>
                    </button>
                  ))}
                </div>

                {byCurrency.length === 0 ? (
                  <div className="card-flat p-10 text-center" data-testid="commission-overview-empty">
                    <Wallet className="w-6 h-6 text-ink-500 mx-auto mb-3" strokeWidth={1.5} />
                    <p className="font-serif text-2xl mb-2">No commission money yet</p>
                    <p className="text-sm text-ink-500 max-w-md mx-auto">
                      Add a partner and a rate card, open a case for an enrolled student, then raise a claim.
                      Expected, claimed and received amounts will appear here per currency.
                    </p>
                    <button className="btn-primary mt-5" data-testid="commission-overview-add-partner" onClick={() => { setTab("partners"); setOpenForm("partners"); }}>
                      Add your first partner
                    </button>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-6">
                    {byCurrency.map((b) => (
                      <div key={b.currency} className="card-flat p-6" data-testid={`commission-currency-${b.currency}`}>
                        <div className="flex items-baseline justify-between mb-4">
                          <h3 className="font-serif text-2xl">{b.currency}</h3>
                          {b.count != null && <span className="text-xs text-ink-500">{b.count} case{b.count === 1 ? "" : "s"}</span>}
                        </div>
                        <dl className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                          {[
                            ["Expected", b.expected], ["Claimed", b.claimed], ["Received (net)", b.received_net],
                            ["Outstanding", b.outstanding], ["Overdue", b.overdue], ["Disputed", b.disputed],
                          ].map(([label, v]) => (
                            <div key={label}>
                              <dt className="text-[11px] font-semibold tracking-[0.14em] uppercase text-ink-500">{label}</dt>
                              <dd className={`font-serif text-xl mt-1 ${label === "Overdue" && amountOf(v) > 0 ? "text-brand" : ""}`}>
                                {money(v, b.currency)}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className="card-flat p-6" data-testid="commission-aging">
                    <h3 className="font-serif text-2xl mb-1 flex items-center gap-2">
                      <Clock className="w-5 h-5 text-brand" strokeWidth={1.5} /> Aging
                    </h3>
                    <p className="text-sm text-ink-500 mb-4">Open claims by how far past their due date they are.</p>
                    {claims.length === 0 ? (
                      <p className="text-sm text-ink-500">No claims raised yet — aging starts once a claim has a due date.</p>
                    ) : (
                      <table className="w-full text-sm">
                        <tbody>
                          {aging.map((a) => (
                            <tr key={a.label} className="border-t border-line first:border-t-0">
                              <td className="py-2.5">{a.label}</td>
                              <td className="py-2.5 text-ink-500">{a.count} claim{a.count === 1 ? "" : "s"}</td>
                              <td className="py-2.5 text-right font-medium">{a.amount}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>

                  <div className="card-flat p-6" data-testid="commission-attention">
                    <h3 className="font-serif text-2xl mb-1 flex items-center gap-2">
                      <AlertTriangle className="w-5 h-5 text-brand" strokeWidth={1.5} /> Needs attention
                    </h3>
                    <p className="text-sm text-ink-500 mb-4">Overdue and disputed claims, straight from the ledger.</p>
                    {overdueClaims.length === 0 && disputedClaims.length === 0 ? (
                      <p className="text-sm text-ink-500">Nothing overdue or disputed right now.</p>
                    ) : (
                      <ul className="space-y-3">
                        {[...overdueClaims.map((c) => ({ c, kind: "Overdue" })),
                          ...disputedClaims.filter((c) => !overdueClaims.includes(c)).map((c) => ({ c, kind: "Disputed" }))]
                          .slice(0, 8)
                          .map(({ c, kind }) => (
                            <li key={`${kind}-${c.id}`} className="flex items-start justify-between gap-3 border-t border-line pt-3 first:border-t-0 first:pt-0">
                              <div>
                                <StatusPill status={kind.toLowerCase()} />
                                <div className="text-sm mt-1.5">
                                  Claim {shortId(c.id)} · due {fmtDate(c.due_date)}
                                </div>
                                {(c.dispute_reason || c.delay_reason) && (
                                  <div className="text-xs text-ink-500 mt-0.5">{labelize(c.dispute_reason || c.delay_reason)}</div>
                                )}
                              </div>
                              <div className="font-serif text-lg whitespace-nowrap">
                                {money(c.outstanding_amount ?? c.claimed_amount, currencyOf(c.claimed_amount))}
                              </div>
                            </li>
                          ))}
                      </ul>
                    )}
                    {(overdueClaims.length > 0 || disputedClaims.length > 0) && (
                      <button className="btn-secondary mt-5" data-testid="commission-attention-claims" onClick={() => setTab("claims")}>
                        Open claims
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* -------------------------------------------------- Partners */}
            {tab === "partners" && (
              <div data-testid="commission-partners">
                <div className="flex justify-end mb-4">{createButton("partners", "New partner")}</div>
                {openForm === "partners" && (
                  <Panel title="New partner" testid="partner-form" onClose={() => setOpenForm(null)} onSubmit={submitPartner}>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <Field label="Name">
                        <input className="input-flat" required value={partnerForm.name}
                          onChange={(e) => setPartnerForm({ ...partnerForm, name: e.target.value })}
                          data-testid="partner-name" placeholder="e.g. ApplyBoard" />
                      </Field>
                      <Field label="Type">
                        <Select value={partnerForm.type} options={PARTNER_TYPES} testid="partner-type"
                          onChange={(e) => setPartnerForm({ ...partnerForm, type: e.target.value })} />
                      </Field>
                      <Field label="Payment terms — net days">
                        <input type="number" min="0" className="input-flat" value={partnerForm.net_days}
                          onChange={(e) => setPartnerForm({ ...partnerForm, net_days: e.target.value })}
                          data-testid="partner-net-days" />
                      </Field>
                      <Field label="Payment terms — anchor" hint="The event the net-days clock starts from, claim_raised, census_date or enrollment_date.">
                        <input className="input-flat" value={partnerForm.anchor}
                          onChange={(e) => setPartnerForm({ ...partnerForm, anchor: e.target.value })}
                          data-testid="partner-anchor" placeholder="claim_raised" />
                      </Field>
                    </div>
                    {submitRow("partner-create", "Add partner", !partnerForm.name.trim())}
                  </Panel>
                )}
                <TableShell testid="partners-table" head={["Partner", "Type", "Payment terms", "Added"]}
                  note={showingNote("partners", partners.length)}>
                  {partners.length === 0 && (
                    <EmptyRow colSpan={4}>No partners yet. Add the aggregator, master agent, pathway provider or institution that pays you.</EmptyRow>
                  )}
                  {partners.map((p) => (
                    <tr key={p.id} className={trCls} data-testid={`partner-row-${p.id}`}>
                      <td className={`${tdCls} font-medium`}>{p.name || "—"}</td>
                      <td className={tdCls}><StatusPill status={p.type} /></td>
                      <td className={tdCls}>
                        {p.default_payment_terms
                          ? `Net ${p.default_payment_terms.net_days ?? "—"}${p.default_payment_terms.anchor ? ` from ${labelize(p.default_payment_terms.anchor)}` : ""}`
                          : "—"}
                      </td>
                      <td className={`${tdCls} text-ink-500`}>{fmtDate(p.created_at)}</td>
                    </tr>
                  ))}
                </TableShell>
              </div>
            )}

            {/* ------------------------------------------------ Rate cards */}
            {tab === "rate-cards" && (
              <div data-testid="commission-rate-cards">
                <div className="flex justify-end mb-4">{createButton("rate-cards", "New rate card")}</div>
                {openForm === "rate-cards" && (
                  <Panel title="New rate card" testid="rate-card-form" onClose={() => setOpenForm(null)} onSubmit={submitRateCard}>
                    {partners.length === 0 && (
                      <p className="text-sm text-brand mb-4">Add a partner first — a rate card belongs to the partner who pays it.</p>
                    )}
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                      <Field label="Partner">
                        <Select value={rateForm.partner_id} options={partnerOptions} testid="rate-partner" required
                          placeholder="Select partner"
                          onChange={(e) => setRateForm({ ...rateForm, partner_id: e.target.value })} />
                      </Field>
                      <Field label="University name">
                        <input className="input-flat" value={rateForm.university_name}
                          onChange={(e) => setRateForm({ ...rateForm, university_name: e.target.value })}
                          data-testid="rate-university-name" placeholder="e.g. University of Melbourne" />
                      </Field>
                      <Field label="University ID (optional)">
                        <input className="input-flat" value={rateForm.university_id}
                          onChange={(e) => setRateForm({ ...rateForm, university_id: e.target.value })}
                          data-testid="rate-university-id" />
                      </Field>
                      <Field label="Program level">
                        <input className="input-flat" value={rateForm.program_level}
                          onChange={(e) => setRateForm({ ...rateForm, program_level: e.target.value })}
                          data-testid="rate-program-level" placeholder="e.g. postgraduate" />
                      </Field>
                      <Field label="Intake">
                        <input className="input-flat" value={rateForm.intake}
                          onChange={(e) => setRateForm({ ...rateForm, intake: e.target.value })}
                          data-testid="rate-intake" placeholder="e.g. 2027-02" />
                      </Field>
                      <Field label="Currency">
                        <Select value={rateForm.currency} options={CURRENCIES} testid="rate-currency"
                          onChange={(e) => setRateForm({ ...rateForm, currency: e.target.value })} />
                      </Field>
                      <Field label="Rate type">
                        <Select value={rateForm.rate_type} options={RATE_TYPES} testid="rate-type"
                          onChange={(e) => setRateForm({ ...rateForm, rate_type: e.target.value })} />
                      </Field>
                      <Field label={rateForm.rate_type === "percentage" ? "Rate value (%)" : "Rate value (flat amount)"}>
                        <input type="number" min="0" step="any" className="input-flat" required value={rateForm.rate_value}
                          onChange={(e) => setRateForm({ ...rateForm, rate_value: e.target.value })}
                          data-testid="rate-value" placeholder={rateForm.rate_type === "percentage" ? "e.g. 15" : "e.g. 2500"} />
                      </Field>
                      <Field label="Commission base">
                        <Select value={rateForm.commission_base} options={COMMISSION_BASES} testid="rate-base"
                          onChange={(e) => setRateForm({ ...rateForm, commission_base: e.target.value })} />
                      </Field>
                      <Field label="Base cap amount (optional)">
                        <input type="number" min="0" step="any" className="input-flat" value={rateForm.base_cap_amount}
                          onChange={(e) => setRateForm({ ...rateForm, base_cap_amount: e.target.value })}
                          data-testid="rate-base-cap" />
                      </Field>
                      <Field label="Commission cap amount (optional)">
                        <input type="number" min="0" step="any" className="input-flat" value={rateForm.commission_cap_amount}
                          onChange={(e) => setRateForm({ ...rateForm, commission_cap_amount: e.target.value })}
                          data-testid="rate-commission-cap" />
                      </Field>
                      <Field label="Tax treatment">
                        <Select value={rateForm.tax_treatment} options={TAX_TREATMENTS} testid="rate-tax-treatment"
                          onChange={(e) => setRateForm({ ...rateForm, tax_treatment: e.target.value })} />
                      </Field>
                      <Field label="Tax rate override (optional)">
                        <input type="number" min="0" step="any" className="input-flat" value={rateForm.tax_rate_override}
                          onChange={(e) => setRateForm({ ...rateForm, tax_rate_override: e.target.value })}
                          data-testid="rate-tax-override" />
                      </Field>
                    </div>
                    {submitRow("rate-create", "Add rate card",
                      !rateForm.partner_id || rateForm.rate_value === "")}
                  </Panel>
                )}
                <TableShell testid="rate-cards-table" head={["Partner", "University", "Level / intake", "Rate", "Base", "Caps", "Tax"]}
                  note={showingNote("rateCards", rateCards.length)}>
                  {rateCards.length === 0 && (
                    <EmptyRow colSpan={7}>No rate cards yet. Without one, a case cannot compute its expected commission.</EmptyRow>
                  )}
                  {rateCards.map((r) => (
                    <tr key={r.id} className={trCls} data-testid={`rate-card-row-${r.id}`}>
                      <td className={`${tdCls} font-medium`}>{partnerName(r.partner_id)}</td>
                      <td className={tdCls}>{r.university_name || shortId(r.university_id)}</td>
                      <td className={tdCls}>{[labelize(r.program_level), r.intake].filter((x) => x && x !== "—").join(" · ") || "—"}</td>
                      <td className={`${tdCls} font-medium`}>
                        {r.rate_type === "percentage" ? `${r.rate_value}%` : money(r.rate_value, r.currency)}
                      </td>
                      <td className={tdCls}>{labelize(r.commission_base)}</td>
                      <td className={tdCls}>
                        {[
                          r.base_cap_amount != null ? `Base ≤ ${money(r.base_cap_amount, r.currency)}` : null,
                          r.commission_cap_amount != null ? `Commission ≤ ${money(r.commission_cap_amount, r.currency)}` : null,
                        ].filter(Boolean).join(" · ") || "—"}
                      </td>
                      <td className={tdCls}>
                        {labelize(r.tax_treatment)}
                        {r.tax_rate_override != null ? ` (${r.tax_rate_override})` : ""}
                      </td>
                    </tr>
                  ))}
                </TableShell>
              </div>
            )}

            {/* ----------------------------------------------------- Cases */}
            {tab === "cases" && (
              <div data-testid="commission-cases">
                <div className="flex justify-end mb-4">{createButton("cases", "New case")}</div>
                {openForm === "cases" && (
                  <Panel title="New commission case" testid="case-form" onClose={() => setOpenForm(null)} onSubmit={submitCase}>
                    {students.length === 0 && (
                      <p className="text-sm text-brand mb-4">No students loaded — add a student first, then open their commission case.</p>
                    )}
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                      <Field label="Student">
                        <Select value={caseForm.student_id} testid="case-student" required placeholder="Select student"
                          options={students.map((s) => ({ value: s.id, label: s.full_name || shortId(s.id) }))}
                          onChange={(e) => setCaseForm({ ...caseForm, student_id: e.target.value })} />
                      </Field>
                      <Field label="University name">
                        <input className="input-flat" value={caseForm.university_name}
                          onChange={(e) => setCaseForm({ ...caseForm, university_name: e.target.value })}
                          data-testid="case-university-name" />
                      </Field>
                      <Field label="University ID (optional)">
                        <input className="input-flat" value={caseForm.university_id}
                          onChange={(e) => setCaseForm({ ...caseForm, university_id: e.target.value })}
                          data-testid="case-university-id" />
                      </Field>
                      <Field label="Program type">
                        <input className="input-flat" value={caseForm.program_type}
                          onChange={(e) => setCaseForm({ ...caseForm, program_type: e.target.value })}
                          data-testid="case-program-type" placeholder="e.g. masters" />
                      </Field>
                      <Field label="Program level">
                        <input className="input-flat" value={caseForm.program_level}
                          onChange={(e) => setCaseForm({ ...caseForm, program_level: e.target.value })}
                          data-testid="case-program-level" placeholder="e.g. postgraduate" />
                      </Field>
                      <Field label="Intake">
                        <input className="input-flat" value={caseForm.intake}
                          onChange={(e) => setCaseForm({ ...caseForm, intake: e.target.value })}
                          data-testid="case-intake" placeholder="e.g. 2027-02" />
                      </Field>
                      <Field label="Payer partner">
                        <Select value={caseForm.payer_partner_id} options={partnerOptions} testid="case-payer"
                          placeholder="No payer partner"
                          onChange={(e) => setCaseForm({ ...caseForm, payer_partner_id: e.target.value })} />
                      </Field>
                      <Field label="Claim chain">
                        <Select value={caseForm.claim_chain} options={CLAIM_CHAINS} testid="case-claim-chain"
                          onChange={(e) => setCaseForm({ ...caseForm, claim_chain: e.target.value })} />
                      </Field>
                      <Field label="Fee base amount">
                        <input type="number" min="0" step="any" className="input-flat" value={caseForm.fee_amount}
                          onChange={(e) => setCaseForm({ ...caseForm, fee_amount: e.target.value })}
                          data-testid="case-fee-amount" placeholder="Tuition the rate applies to" />
                      </Field>
                      <Field label="Fee currency">
                        <Select value={caseForm.fee_currency} options={CURRENCIES} testid="case-fee-currency"
                          onChange={(e) => setCaseForm({ ...caseForm, fee_currency: e.target.value })} />
                      </Field>
                    </div>
                    {submitRow("case-create", "Create case", !caseForm.student_id)}
                  </Panel>
                )}
                <TableShell testid="cases-table" head={["Student", "University", "Payer / chain", "Expected commission", "Status", "Journey", "Actions"]}
                  note={showingNote("cases", cases.length)}>
                  {cases.length === 0 && (
                    <EmptyRow colSpan={7}>No commission cases yet. Open one for each student heading to enrolment.</EmptyRow>
                  )}
                  {cases.map((c) => (
                    <tr key={c.id} className={trCls} data-testid={`case-row-${c.id}`}>
                      <td className={`${tdCls} font-medium`}>
                        {c.student_name || studentName(c.student_id)}
                        <div className="text-xs text-ink-500 font-normal">
                          {[labelize(c.program_level), c.intake].filter((x) => x && x !== "—").join(" · ")}
                        </div>
                      </td>
                      <td className={tdCls}>{c.university_name || shortId(c.university_id)}</td>
                      <td className={tdCls}>
                        {partnerName(c.payer_partner_id)}
                        <div className="text-xs text-ink-500">{labelize(c.claim_chain)}</div>
                      </td>
                      <td className={tdCls}>
                        {c.rate_missing ? (
                          <span className="seg-pill" style={{ background: "#FCE3DC", color: "#A8351E" }}>Rate missing</span>
                        ) : (
                          <span className="font-medium">{money(c.expected_commission, c.fee_base?.currency)}</span>
                        )}
                        {c.fee_base && (
                          <div className="text-xs text-ink-500">on {money(c.fee_base)}</div>
                        )}
                      </td>
                      <td className={tdCls}><StatusPill status={c.case_status || c.status} /></td>
                      <td className={tdCls}><StatusPill status={c.student_journey_stage} /></td>
                      <td className={tdCls}>
                        <div className="flex flex-wrap items-center gap-2">
                          <select
                            className="input-flat !w-auto !py-1.5 text-sm"
                            data-testid={`case-progress-stage-${c.id}`}
                            value={progressStage[c.id] || (PROGRESS_STAGES.includes(c.student_journey_stage) ? c.student_journey_stage : "offer")}
                            onChange={(e) => setProgressStage({ ...progressStage, [c.id]: e.target.value })}
                          >
                            {PROGRESS_STAGES.map((s) => <option key={s} value={s}>{labelize(s)}</option>)}
                          </select>
                          <button
                            className="btn-secondary !px-3 !py-1.5 text-sm"
                            data-testid={`case-progress-${c.id}`}
                            disabled={busy === `progress-${c.id}`}
                            onClick={() => progressCase(c)}
                          >
                            {busy === `progress-${c.id}` ? "Saving…" : "Progress"}
                          </button>
                          <button
                            className="btn-primary !px-3 !py-1.5 text-sm"
                            data-testid={`case-raise-claim-${c.id}`}
                            disabled={busy === `raise-${c.id}`}
                            onClick={() => raiseClaim(c)}
                          >
                            {busy === `raise-${c.id}` ? "Raising…" : "Raise claim"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </TableShell>
              </div>
            )}

            {/* ---------------------------------------------------- Claims */}
            {tab === "claims" && (
              <div data-testid="commission-claims">
                <div className="flex flex-wrap items-center gap-2 mb-4">
                  <button
                    data-testid="claim-filter-all"
                    onClick={() => setClaimStatusFilter("")}
                    className={`px-3 py-1.5 rounded-sm text-sm border transition-colors ${!claimStatusFilter ? "border-brand bg-brand/10 text-brand" : "border-line hover:bg-surface-alt"}`}
                  >
                    All <span className="text-ink-500 ml-1">{claims.length}</span>
                  </button>
                  {claimStatuses.map((s) => (
                    <button
                      key={s}
                      data-testid={`claim-filter-${s}`}
                      onClick={() => setClaimStatusFilter(s)}
                      className={`px-3 py-1.5 rounded-sm text-sm border transition-colors ${claimStatusFilter === s ? "border-brand bg-brand/10 text-brand" : "border-line hover:bg-surface-alt"}`}
                    >
                      {labelize(s)} <span className="text-ink-500 ml-1">{claims.filter((c) => c.status === s).length}</span>
                    </button>
                  ))}
                </div>

                {claimAction && (
                  <Panel
                    title={
                      claimAction.kind === "delay" ? `Delay reason — claim ${shortId(claimAction.id)}`
                        : claimAction.kind === "write-off" ? `Write off claim ${shortId(claimAction.id)}`
                        : `Void claim ${shortId(claimAction.id)}`
                    }
                    testid="claim-action-form"
                    onSubmit={submitClaimAction}
                    onClose={() => setClaimAction(null)}
                  >
                    {claimAction.kind === "delay" ? (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <Field label="Delay reason" hint="awaiting_po, vendor_registration, portal_submission, tax_docs_pending, under_review or no_response">
                          <input className="input-flat" value={claimActionForm.delay_reason}
                            onChange={(e) => setClaimActionForm({ ...claimActionForm, delay_reason: e.target.value })}
                            data-testid="claim-delay-reason" />
                        </Field>
                        <Field label="Note">
                          <input className="input-flat" value={claimActionForm.note}
                            onChange={(e) => setClaimActionForm({ ...claimActionForm, note: e.target.value })}
                            data-testid="claim-delay-note" />
                        </Field>
                      </div>
                    ) : (
                      <Field label="Reason (required)"
                        hint={claimAction.kind === "write-off"
                          ? "This records the claim as uncollectable. The reason stays on the ledger."
                          : "This cancels the claim as if raised in error. The reason stays on the ledger."}>
                        <input className="input-flat" value={claimActionForm.reason}
                          onChange={(e) => setClaimActionForm({ ...claimActionForm, reason: e.target.value })}
                          data-testid="claim-action-reason" />
                      </Field>
                    )}
                    <div className="flex justify-end gap-2 mt-6">
                      <button type="button" className="btn-secondary" onClick={() => setClaimAction(null)}>Cancel</button>
                      <button
                        type="submit" className="btn-primary flex items-center gap-2"
                        data-testid="claim-action-submit"
                        disabled={
                          busy === `claim-${claimAction.id}` ||
                          (claimAction.kind === "delay" ? !claimActionForm.delay_reason.trim() : !claimActionForm.reason.trim())
                        }
                      >
                        {busy === `claim-${claimAction.id}` && <Loader2 className="w-4 h-4 animate-spin" />}
                        {claimAction.kind === "delay" ? "Save delay reason" : claimAction.kind === "write-off" ? "Write off" : "Void claim"}
                      </button>
                    </div>
                  </Panel>
                )}

                <TableShell testid="claims-table" head={["Claim", "Status", "Claimed", "Received (net)", "Outstanding", "Due", "Reason", "Actions"]}
                  note={showingNote("claims", claims.length)}>
                  {visibleClaims.length === 0 && (
                    <EmptyRow colSpan={8}>
                      {claims.length === 0
                        ? "No claims yet. Raise one from a case once the student passes the claimable stage."
                        : "No claims with this status."}
                    </EmptyRow>
                  )}
                  {visibleClaims.map((c) => {
                    const cur = currencyOf(c.claimed_amount, currencyOf(c.outstanding_amount));
                    const terminal = TERMINAL_CLAIM_STATUSES.includes(String(c.status || "").toLowerCase());
                    return (
                      <tr key={c.id} className={trCls} data-testid={`claim-row-${c.id}`}>
                        <td className={`${tdCls} font-medium`}>
                          {shortId(c.id)}
                          {c.case_id && <div className="text-xs text-ink-500 font-normal">Case {shortId(c.case_id)}</div>}
                        </td>
                        <td className={tdCls}>
                          <StatusPill status={c.status} />
                          {isOverdueClaim(c) && String(c.status).toLowerCase() !== "overdue" && (
                            <div className="mt-1"><StatusPill status="overdue" /></div>
                          )}
                        </td>
                        <td className={tdCls}>{money(c.claimed_amount)}</td>
                        <td className={tdCls}>{money(c.amount_received_net, cur)}</td>
                        <td className={`${tdCls} font-medium`}>{money(c.outstanding_amount, cur)}</td>
                        <td className={tdCls}>{fmtDate(c.due_date)}</td>
                        <td className={tdCls}>
                          {c.dispute_reason
                            ? <span>Dispute: {labelize(c.dispute_reason)}</span>
                            : c.delay_reason
                              ? <span>Delay: {labelize(c.delay_reason)}</span>
                              : "—"}
                        </td>
                        <td className={tdCls}>
                          {terminal ? <span className="text-ink-500 text-xs">Closed</span> : (
                            <div className="flex flex-wrap gap-2">
                              <button className="btn-secondary !px-3 !py-1.5 text-sm" data-testid={`claim-delay-${c.id}`}
                                onClick={() => { setClaimAction({ id: c.id, kind: "delay" }); setClaimActionForm({ delay_reason: c.delay_reason || "", note: "", reason: "" }); }}>
                                Delay reason
                              </button>
                              <button className="btn-secondary !px-3 !py-1.5 text-sm" data-testid={`claim-write-off-${c.id}`}
                                onClick={() => { setClaimAction({ id: c.id, kind: "write-off" }); setClaimActionForm({ delay_reason: "", note: "", reason: "" }); }}>
                                Write off
                              </button>
                              <button className="btn-secondary !px-3 !py-1.5 text-sm" data-testid={`claim-void-${c.id}`}
                                onClick={() => { setClaimAction({ id: c.id, kind: "void" }); setClaimActionForm({ delay_reason: "", note: "", reason: "" }); }}>
                                Void
                              </button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </TableShell>
              </div>
            )}

            {/* ----------------------------------------------- Remittances */}
            {tab === "remittances" && (
              <div data-testid="commission-remittances">
                <div className="flex justify-end mb-4">{createButton("remittances", "New remittance")}</div>
                {openForm === "remittances" && (
                  <Panel title="Record remittance" testid="remittance-form" onClose={() => setOpenForm(null)} onSubmit={submitRemittance}>
                    {partners.length === 0 && (
                      <p className="text-sm text-brand mb-4">Add a partner first — a remittance comes from a partner.</p>
                    )}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <Field label="Partner">
                        <Select value={remittanceForm.partner_id} options={partnerOptions} testid="remittance-partner" required
                          placeholder="Select partner"
                          onChange={(e) => setRemittanceForm({ ...remittanceForm, partner_id: e.target.value })} />
                      </Field>
                      <Field label="Remittance reference">
                        <input className="input-flat" value={remittanceForm.remittance_reference}
                          onChange={(e) => setRemittanceForm({ ...remittanceForm, remittance_reference: e.target.value })}
                          data-testid="remittance-reference" placeholder="Bank / partner reference" />
                      </Field>
                      <Field label="Received amount">
                        <input type="number" min="0" step="any" className="input-flat" required value={remittanceForm.received_amount}
                          onChange={(e) => setRemittanceForm({ ...remittanceForm, received_amount: e.target.value })}
                          data-testid="remittance-amount" />
                      </Field>
                      <Field label="Received currency">
                        <Select value={remittanceForm.received_currency} options={CURRENCIES} testid="remittance-currency"
                          onChange={(e) => setRemittanceForm({ ...remittanceForm, received_currency: e.target.value })} />
                      </Field>
                    </div>
                    {submitRow("remittance-create", "Record remittance",
                      !remittanceForm.partner_id || remittanceForm.received_amount === "")}
                  </Panel>
                )}

                <TableShell testid="remittances-table" head={["Partner", "Received", "Reference", "Lines", "Recorded", "Actions"]}
                  note={showingNote("remittances", remittances.length)}>
                  {remittances.length === 0 && (
                    <EmptyRow colSpan={6}>No remittances recorded yet. When money lands, record it here and allocate it to claims.</EmptyRow>
                  )}
                  {remittances.map((r) => (
                    <Fragment key={r.id}>
                      <tr className={trCls} data-testid={`remittance-row-${r.id}`}>
                        <td className={`${tdCls} font-medium`}>{partnerName(r.partner_id)}</td>
                        <td className={`${tdCls} font-medium`}>{money(r.received_amount, r.received_currency)}</td>
                        <td className={tdCls}>{r.remittance_reference || "—"}</td>
                        <td className={tdCls}>{Array.isArray(r.lines) ? r.lines.length : "—"}</td>
                        <td className={`${tdCls} text-ink-500`}>{fmtDate(r.received_at || r.created_at)}</td>
                        <td className={tdCls}>
                          <button
                            className="btn-secondary !px-3 !py-1.5 text-sm"
                            data-testid={`remittance-allocate-${r.id}`}
                            onClick={() => setAllocateFor(allocateFor === r.id ? null : r.id)}
                          >
                            {allocateFor === r.id ? "Close" : "Allocate to claim"}
                          </button>
                        </td>
                      </tr>
                      {allocateFor === r.id && (
                        <tr key={`${r.id}-allocate`} className="border-t border-line bg-canvas/60">
                          <td colSpan={6} className="px-5 py-5">
                            <div data-testid={`allocate-form-${r.id}`}>
                              <h4 className="font-serif text-xl mb-4">Allocate {money(r.received_amount, r.received_currency)} from {partnerName(r.partner_id)}</h4>
                              {claims.length === 0 ? (
                                <p className="text-sm text-ink-500">No claims to allocate against yet — raise a claim from a case first.</p>
                              ) : (
                                <>
                                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                                    <Field label="Claim">
                                      <Select value={allocateForm.claim_id} testid="allocate-claim" required placeholder="Select claim"
                                        options={claims.map((c) => ({
                                          value: c.id,
                                          label: `${shortId(c.id)} · ${labelize(c.status)} · outstanding ${money(c.outstanding_amount, currencyOf(c.claimed_amount))}`,
                                        }))}
                                        onChange={(e) => setAllocateForm({ ...allocateForm, claim_id: e.target.value })} />
                                    </Field>
                                    <Field label="Line type">
                                      <input className="input-flat" value={allocateForm.line_type}
                                        onChange={(e) => setAllocateForm({ ...allocateForm, line_type: e.target.value })}
                                        data-testid="allocate-line-type" placeholder="commission" />
                                    </Field>
                                    <Field label="Gross amount">
                                      <input type="number" min="0" step="any" className="input-flat" required value={allocateForm.gross_amount}
                                        onChange={(e) => setAllocateForm({ ...allocateForm, gross_amount: e.target.value })}
                                        data-testid="allocate-gross" />
                                    </Field>
                                    <Field label="Deduction (optional)">
                                      <Select value={allocateForm.deduction_category} options={DEDUCTION_CATEGORIES}
                                        testid="allocate-deduction-category" placeholder="No deduction"
                                        onChange={(e) => setAllocateForm({ ...allocateForm, deduction_category: e.target.value })} />
                                    </Field>
                                    <Field label="Deduction amount">
                                      <input type="number" min="0" step="any" className="input-flat" value={allocateForm.deduction_amount}
                                        disabled={!allocateForm.deduction_category}
                                        onChange={(e) => setAllocateForm({ ...allocateForm, deduction_amount: e.target.value })}
                                        data-testid="allocate-deduction-amount" />
                                    </Field>
                                    <Field label="Deduction note">
                                      <input className="input-flat" value={allocateForm.deduction_note}
                                        disabled={!allocateForm.deduction_category}
                                        onChange={(e) => setAllocateForm({ ...allocateForm, deduction_note: e.target.value })}
                                        data-testid="allocate-deduction-note" />
                                    </Field>
                                  </div>
                                  <div className="flex justify-end gap-2 mt-5">
                                    <button type="button" className="btn-secondary" onClick={() => setAllocateFor(null)}>Cancel</button>
                                    <button
                                      type="button" className="btn-primary flex items-center gap-2"
                                      data-testid="allocate-submit"
                                      disabled={busy === `allocate-${r.id}` || !allocateForm.claim_id || allocateForm.gross_amount === ""}
                                      onClick={() => submitAllocate(r.id)}
                                    >
                                      {busy === `allocate-${r.id}` && <Loader2 className="w-4 h-4 animate-spin" />} Allocate line
                                    </button>
                                  </div>
                                </>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </TableShell>
              </div>
            )}
          </>
        )}
      </div>
    </Layout>
  );
}
