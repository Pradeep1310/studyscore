import { useEffect, useState, useCallback } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import {
  Shield, ChevronLeft, ChevronRight, Filter, User, Trash2,
  RefreshCw, Loader2, Send, Plug, Users as UsersIcon,
} from "lucide-react";

const ACTION_ICON = {
  "student.purged":                          { icon: Trash2, tone: "danger",  label: "Student purged (GDPR)" },
  "student.segment_changed":                 { icon: UsersIcon, tone: "muted",   label: "Segment changed" },
  "student.stage_changed":                   { icon: UsersIcon, tone: "muted",   label: "Stage changed" },
  "integration.sync_backlog_triggered":      { icon: Send,   tone: "success", label: "Backlog sync triggered" },
  "integration.google_ads.configured":       { icon: Plug,   tone: "success", label: "Google Ads configured" },
  "integration.google_ads.disconnected":     { icon: Plug,   tone: "warning", label: "Google Ads disconnected" },
};

const TONES = {
  muted:   { color: "#5B6B7F", bg: "#F4F7FD" },
  warning: { color: "#9A6206", bg: "#FEF3D8" },
  success: { color: "#177245", bg: "#E2F3E9" },
  danger:  { color: "#B3261E", bg: "#FDECEA" },
};

const ACTION_OPTIONS = [
  { value: "", label: "All actions" },
  { value: "student.purged", label: "Student purged (GDPR)" },
  { value: "student.segment_changed", label: "Segment changed" },
  { value: "student.stage_changed", label: "Stage changed" },
  { value: "integration.sync_backlog_triggered", label: "Backlog sync triggered" },
  { value: "integration.google_ads.configured", label: "Google Ads configured" },
  { value: "integration.google_ads.disconnected", label: "Google Ads disconnected" },
];

const TARGET_OPTIONS = [
  { value: "", label: "All targets" },
  { value: "student", label: "Students" },
  { value: "integration", label: "Integrations" },
  { value: "tenant", label: "Tenant" },
];

export default function AuditLogs() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const [target, setTarget] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ page: String(page), per_page: "25" });
      if (action) params.set("action", action);
      if (target) params.set("target_type", target);
      const { data } = await api.get(`/audit-logs?${params.toString()}`);
      setData(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not load audit logs");
    } finally { setLoading(false); }
  }, [page, action, target]);

  useEffect(() => { load(); }, [load]);

  const total = data?.total ?? 0;
  const pages = data?.pages ?? 1;
  const items = data?.items ?? [];

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl" data-testid="audit-logs-page">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between mb-1">
          <div>
            <div className="label-eyebrow mb-3 flex items-center gap-2">
              <Shield className="w-3.5 h-3.5" strokeWidth={1.5} /> Compliance
            </div>
            <h1 className="font-serif text-4xl sm:text-5xl font-bold tracking-tight">Audit Logs</h1>
            <p className="text-ink-700 mt-2 max-w-2xl">
              Every status transition, purge, and integration trigger is written here.
              Immutable · tenant-scoped · owner-only visibility.
            </p>
          </div>
          <button
            onClick={load}
            className="btn-secondary flex items-center gap-2 sm:mt-4"
            data-testid="audit-refresh-btn"
            disabled={loading}
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" strokeWidth={1.5} />}
            Refresh
          </button>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-3 mt-8 mb-5 pb-4 border-b border-line">
          <Filter className="w-4 h-4 text-ink-500" strokeWidth={1.5} />
          <select
            value={action}
            onChange={(e) => { setPage(1); setAction(e.target.value); }}
            className="input-flat py-1.5"
            data-testid="audit-filter-action"
          >
            {ACTION_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <select
            value={target}
            onChange={(e) => { setPage(1); setTarget(e.target.value); }}
            className="input-flat py-1.5"
            data-testid="audit-filter-target"
          >
            {TARGET_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <div className="ml-auto text-sm text-ink-500" data-testid="audit-total-count">
            {loading ? "…" : `${total} events`}
          </div>
        </div>

        {/* Table */}
        <div className="bg-white border border-line rounded-md overflow-x-auto">
          <table className="w-full text-sm" data-testid="audit-log-table">
            <thead>
              <tr className="bg-surface-alt/60 text-left text-[10px] uppercase tracking-[0.12em] text-ink-500">
                <th className="px-5 py-3 w-48">Timestamp</th>
                <th className="px-5 py-3">Action</th>
                <th className="px-5 py-3">Affected</th>
                <th className="px-5 py-3">Actor</th>
                <th className="px-5 py-3">Details</th>
              </tr>
            </thead>
            <tbody>
              {loading && (
                <tr><td colSpan={5} className="px-5 py-12 text-center text-ink-500">
                  <Loader2 className="w-5 h-5 animate-spin inline-block mr-2" /> Loading audit log…
                </td></tr>
              )}
              {!loading && items.length === 0 && (
                <tr><td colSpan={5} className="px-5 py-12 text-center text-ink-500">
                  No events yet. Actions like student purges, integration changes, and status transitions will appear here.
                </td></tr>
              )}
              {!loading && items.map((row) => {
                const meta = ACTION_ICON[row.action] || { icon: Shield, tone: "muted", label: row.action };
                const Icon = meta.icon;
                const tone = TONES[meta.tone];
                return (
                  <tr key={row.id} className="border-t border-line hover:bg-canvas/40" data-testid={`audit-row-${row.id}`}>
                    <td className="px-5 py-3 text-ink-700 whitespace-nowrap">
                      {new Date(row.at).toLocaleString(undefined, {
                        month: "short", day: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit"
                      })}
                    </td>
                    <td className="px-5 py-3">
                      <span
                        className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium"
                        style={{ background: tone.bg, color: tone.color }}
                      >
                        <Icon className="w-3.5 h-3.5" strokeWidth={1.5} />
                        {meta.label}
                      </span>
                    </td>
                    <td className="px-5 py-3">
                      <div className="text-ink-900 font-medium">{row.target_name || "—"}</div>
                      <div className="text-[10px] text-ink-500 uppercase tracking-wider">{row.target_type}</div>
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-1.5 text-ink-900">
                        <User className="w-3 h-3 text-ink-500" />
                        {row.actor_name}
                      </div>
                      {row.actor_role && (
                        <div className="text-[10px] text-ink-500 uppercase tracking-wider">{row.actor_role.replace("_", " ")}</div>
                      )}
                    </td>
                    <td className="px-5 py-3 text-xs text-ink-500 max-w-md">
                      <MetaCell meta={row.meta} action={row.action} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="flex items-center justify-between mt-4">
          <div className="text-xs text-ink-500" data-testid="audit-pagination-label">
            Page {page} of {pages}
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page <= 1 || loading}
              className="btn-secondary flex items-center gap-1 py-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
              data-testid="audit-prev-page"
            >
              <ChevronLeft className="w-4 h-4" /> Prev
            </button>
            <button
              onClick={() => setPage((p) => Math.min(pages, p + 1))}
              disabled={page >= pages || loading}
              className="btn-secondary flex items-center gap-1 py-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
              data-testid="audit-next-page"
            >
              Next <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </Layout>
  );
}

function MetaCell({ meta, action }) {
  if (!meta || Object.keys(meta).length === 0) return <span>—</span>;
  if (action === "student.segment_changed" || action === "student.stage_changed") {
    return <span><span className="text-ink-500">{meta.from ?? "∅"}</span> → <span className="text-ink-900 font-medium">{meta.to}</span></span>;
  }
  if (action === "student.purged") {
    const parts = [];
    if (meta.email_present) parts.push("email hashed");
    if (meta.phone_present) parts.push("phone hashed");
    if (meta.providers_notified?.length) parts.push(`notified: ${meta.providers_notified.join(" + ")}`);
    return <span>{parts.join(" · ") || "—"}</span>;
  }
  if (action === "integration.sync_backlog_triggered") {
    return <span>{meta.buffered} leads → {meta.providers?.join(" + ")}</span>;
  }
  if (action === "integration.google_ads.configured") {
    return <span>status = <span className="font-medium text-ink-900">{meta.status?.replace("_", " ")}</span></span>;
  }
  if (action === "integration.google_ads.disconnected") {
    return <span>revoked at Google: {meta.revoked_at_google ? "yes" : "no"}</span>;
  }
  return <span className="font-mono text-[10px]">{JSON.stringify(meta)}</span>;
}
