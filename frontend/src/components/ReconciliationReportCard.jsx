import { useEffect, useState, useCallback } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import {
  Activity, RefreshCw, Loader2, TrendingUp, TrendingDown,
  AlertTriangle, CheckCircle2, MinusCircle,
} from "lucide-react";

// ---------------------------------------------------------------
// Trust-visibility card for the Google Ads settings section.
//
// Purpose: give agency admins a clean at-a-glance view of the
// automated reconciliation pipeline — the automation that heals
// missed segment-transition events — plus a manual override
// they can invoke without engineering support.
//
// Reads:  GET  /api/integrations/google/reconciliation-summary
// Writes: POST /api/integrations/google/trigger-resync
// ---------------------------------------------------------------

const HEALTH_STYLES = {
  active:  { color: "#3C5A4F", bg: "#DCE7E2", Icon: CheckCircle2 },
  warning: { color: "#8A4E18", bg: "#FBE8D2", Icon: AlertTriangle },
  error:   { color: "#A8351E", bg: "#FCE3DC", Icon: AlertTriangle },
  unknown: { color: "#5C5853", bg: "#F1EFEA", Icon: MinusCircle },
};

const _fmtDate = (iso) => {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    month: "short", day: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
};

export default function ReconciliationReportCard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [resyncing, setResyncing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/integrations/google/reconciliation-summary");
      setData(data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not load reconciliation summary");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const triggerResync = async () => {
    setResyncing(true);
    try {
      const { data: r } = await api.post("/integrations/google/trigger-resync");
      const parts = [];
      if (r.add_buffered)    parts.push(`${r.add_buffered} added`);
      if (r.remove_buffered) parts.push(`${r.remove_buffered} removed`);
      toast.success(
        "Full re-sync complete",
        { description: parts.length ? parts.join(" · ") : "Everything is already in sync." },
      );
      await load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Re-sync failed");
    } finally {
      setResyncing(false);
    }
  };

  const health = data?.health || { state: "unknown", label: "…" };
  const healthStyle = HEALTH_STYLES[health.state] || HEALTH_STYLES.unknown;
  const runs = data?.runs || [];

  return (
    <div
      className="border-t border-line pt-5"
      data-testid="reconciliation-report-card"
    >
      {/* -------- TOP ROW: health badge + manual override -------- */}
      <div className="flex items-center justify-between gap-3 flex-wrap mb-4">
        <div className="flex items-center gap-3">
          <div className="label-eyebrow flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5" strokeWidth={1.5} />
            Reconciliation Report
          </div>
          <span
            className="inline-flex items-center gap-1.5 rounded-sm px-2 py-1 text-[11px] font-medium"
            style={{ background: healthStyle.bg, color: healthStyle.color }}
            data-testid={`recon-health-${health.state}`}
          >
            <healthStyle.Icon className="w-3.5 h-3.5" strokeWidth={1.5} />
            {health.label}
          </span>
        </div>

        <button
          onClick={triggerResync}
          disabled={resyncing || loading}
          className="btn-secondary flex items-center gap-2"
          data-testid="recon-trigger-resync-btn"
        >
          {resyncing
            ? <Loader2 className="w-4 h-4 animate-spin" />
            : <RefreshCw className="w-4 h-4" strokeWidth={1.5} />
          }
          {resyncing ? "Re-syncing…" : "Trigger Full Re-Sync"}
        </button>
      </div>

      <p className="text-xs text-ink-500 mb-4 leading-relaxed max-w-2xl">
        Reconciliation is our safety net for the automatic sync. It cross-checks every
        cold/lost student against your Google audience once every 24 hours and heals
        any missed events. You can run it on demand any time.
      </p>

      {/* -------- MIDDLE SECTION: last 3 runs -------- */}
      <div
        className="border border-line rounded-sm overflow-hidden"
        data-testid="recon-runs-table"
      >
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-surface-alt/60 text-left text-[10px] uppercase tracking-[0.12em] text-ink-500">
              <th className="px-4 py-2.5">Run</th>
              <th className="px-4 py-2.5 text-right">Leads Synced (+)</th>
              <th className="px-4 py-2.5 text-right">Leads Removed (−)</th>
              <th className="px-4 py-2.5 text-right">Sync Errors (!)</th>
              <th className="px-4 py-2.5">Trigger</th>
            </tr>
          </thead>
          <tbody>
            {loading && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-ink-500">
                  <Loader2 className="w-4 h-4 animate-spin inline-block mr-2" />
                  Loading recent runs…
                </td>
              </tr>
            )}
            {!loading && runs.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-ink-500 text-xs">
                  No reconciliation runs yet. The first scheduled run happens within 24 hours of connection,
                  or click <strong>Trigger Full Re-Sync</strong> above to run it now.
                </td>
              </tr>
            )}
            {!loading && runs.map((r) => (
              <RunRow key={r.run_id} run={r} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------
// Row renderer — colour anchors so scanning is fast:
//   green pill  → non-zero add / remove counts (positive signal)
//   crimson pill → non-zero dead_letter (needs attention)
//   grey pill  → zero values (nothing happened this run — fine)
// ---------------------------------------------------------------
function RunRow({ run }) {
  const failed = run.status === "failed";
  return (
    <tr
      className="border-t border-line hover:bg-canvas/40"
      data-testid={`recon-row-${run.run_id}`}
    >
      <td className="px-4 py-2.5">
        <div className="text-ink-900 font-medium text-xs">
          {_fmtDate(run.run_timestamp)}
        </div>
        {failed && (
          <div className="text-[10px] mt-0.5 text-destructive">
            failed — {run.error_note || "internal error"}
          </div>
        )}
      </td>
      <td className="px-4 py-2.5 text-right">
        <CountBadge value={run.add_buffered_count} tone="success" Icon={TrendingUp} />
      </td>
      <td className="px-4 py-2.5 text-right">
        <CountBadge value={run.remove_buffered_count} tone="success" Icon={TrendingDown} />
      </td>
      <td className="px-4 py-2.5 text-right">
        <CountBadge value={run.dead_letter_count} tone="danger" Icon={AlertTriangle} />
      </td>
      <td className="px-4 py-2.5">
        <span
          className="text-[10px] uppercase tracking-[0.1em] text-ink-500"
          data-testid={`recon-row-${run.run_id}-trigger`}
        >
          {run.triggered_by === "manual" ? "Manual" : "Scheduled"}
        </span>
      </td>
    </tr>
  );
}

// A count "badge" that:
//   - stays grey when value is 0 (visually quiet, "nothing to see here")
//   - lights up in its tone colour when > 0
// This keeps zero-days visually calm without hiding structure.
function CountBadge({ value, tone, Icon }) {
  const n = Number(value ?? 0);
  const active = n > 0;
  const styles = active
    ? (tone === "danger"
        ? { color: "#A8351E", bg: "#FCE3DC" }
        : { color: "#3C5A4F", bg: "#DCE7E2" })
    : { color: "#8A857F", bg: "#F1EFEA" };
  return (
    <span
      className="inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-xs font-medium tabular-nums"
      style={styles}
      data-testid={`recon-badge-${tone}-${active ? "active" : "zero"}`}
    >
      <Icon className="w-3 h-3" strokeWidth={1.5} />
      {n}
    </span>
  );
}
