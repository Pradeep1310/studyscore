import { useState, useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import {
  Facebook, Chrome, CheckCircle2, AlertTriangle, Link2, Unlink,
  ShieldCheck, RefreshCw, Loader2, XCircle,
} from "lucide-react";
import ReconciliationReportCard from "../components/ReconciliationReportCard";
import WebhookEmbedCard from "../components/WebhookEmbedCard";
import CurrencySettingsCard from "../components/CurrencySettingsCard";

const STATUS_META = {
  disconnected:               { label: "Not connected",        tone: "muted"   },
  connected_pending_config:   { label: "Awaiting configuration", tone: "warning" },
  connected:                  { label: "Connected",            tone: "success" },
  reauth_required:            { label: "Reconnect required",   tone: "warning" },
  error:                      { label: "Connection error",     tone: "danger"  },
};

const TONE_STYLES = {
  muted:   { color: "#5B6B7F", bg: "#F4F7FD" },
  warning: { color: "#9A6206", bg: "#FEF3D8" },
  success: { color: "#177245", bg: "#E2F3E9" },
  danger:  { color: "#B3261E", bg: "#FDECEA" },
};

// -------- Utility: 10-digit customer ID → XXX-XXX-XXXX display --------
const formatCustomerId = (raw = "") => {
  const digits = String(raw).replace(/\D/g, "").slice(0, 10);
  if (digits.length <= 3) return digits;
  if (digits.length <= 6) return `${digits.slice(0, 3)}-${digits.slice(3)}`;
  return `${digits.slice(0, 3)}-${digits.slice(3, 6)}-${digits.slice(6)}`;
};

// ============================================================
// Google Ads Card
// ============================================================

function GoogleAdsCard({ backendUrl }) {
  const [ga, setGa] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [params] = useSearchParams();

  // Form state (used for connected_pending_config)
  const [customerId, setCustomerId] = useState("");
  const [loginAccountId, setLoginAccountId] = useState("");
  const [userListId, setUserListId] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [tosAccepted, setTosAccepted] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/integrations/google/status");
      setGa(data.google_ads);
      setCustomerId(data.google_ads?.google_customer_id || "");
      setLoginAccountId(data.google_ads?.login_account_id || "");
      setUserListId(data.google_ads?.user_list_id || "");
      setTosAccepted(!!data.google_ads?.tos_confirmed);

      if (data.google_ads?.connection_status === "connected") {
        const { data: jd } = await api.get("/integrations/google/jobs?limit=10");
        setJobs(jd);
      } else {
        setJobs([]);
      }
    } catch {
      toast.error("Could not load Google integration status");
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, []);

  // Surface callback query flags as toasts once
  useEffect(() => {
    const flag = params.get("google");
    if (!flag) return;
    const map = {
      configure:               ["success", "Google account linked. Complete configuration below."],
      denied:                  ["error",   "Google connection was cancelled."],
      state_error:             ["error",   "The connection link expired or was tampered with. Try again."],
      exchange_failed:         ["error",   "Google rejected the authorization. Please retry."],
      retry_no_refresh_token:  ["error",   "Google didn't return a refresh token. Please retry."],
      vault_error:             ["error",   "Internal error securing credentials. Contact support."],
    };
    const entry = map[flag];
    if (entry) toast[entry[0]](entry[1]);
  }, [params]);

  // -------- Actions --------

  const startConnect = async () => {
    try {
      const { data } = await api.get("/integrations/google/connect");
      if (data?.authorization_url) {
        // Top-level browser navigation — the state token carries our
        // tenant/user identity through Google and back to /callback.
        window.location.href = data.authorization_url;
      } else {
        toast.error("Could not start Google OAuth. Contact support.");
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not start Google OAuth");
    }
  };

  const saveConfig = async () => {
    if (!tosAccepted) {
      toast.error("You must accept the Customer Match Terms of Service.");
      return;
    }
    setSaving(true);
    try {
      const { data } = await api.post("/integrations/google/config", {
        google_customer_id: customerId,
        login_account_id: loginAccountId || null,
        user_list_id: userListId || null,
        tos_accepted: tosAccepted,
      });
      toast.success(`Configuration saved (${data.status.replace("_", " ")})`);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Save failed");
    } finally { setSaving(false); }
  };

  const validate = async () => {
    setValidating(true);
    try {
      const { data } = await api.post("/integrations/google/validate");
      toast.success(data.note || "Validation succeeded");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Validation failed");
    } finally { setValidating(false); }
  };

  const disconnect = async () => {
    if (!window.confirm(
      "Disconnect Google Ads?\n\nSyncing will stop. Your credential will be revoked and deleted. Your audience and its members remain in your Google Ads account untouched."
    )) return;
    setDisconnecting(true);
    try {
      await api.post("/integrations/google/disconnect");
      toast.success("Google Ads disconnected");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Disconnect failed");
    } finally { setDisconnecting(false); }
  };

  // -------- Render --------

  if (loading) return (
    <div className="bg-white border border-line rounded-md p-7" data-testid="google-card-loading">
      <div className="flex items-center gap-2 text-ink-500">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading…
      </div>
    </div>
  );

  const status = ga?.connection_status || "disconnected";
  const meta = STATUS_META[status] || STATUS_META.disconnected;
  const toneStyle = TONE_STYLES[meta.tone];

  return (
    <div className="bg-white border border-line rounded-md overflow-hidden" data-testid="google-ads-card">
      {/* Header */}
      <div className="px-6 py-5 border-b border-line flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-md flex items-center justify-center flex-shrink-0" style={{ background: "#FDECEA" }}>
            <Chrome className="w-5 h-5" strokeWidth={1.5} style={{ color: "#B3261E" }} />
          </div>
          <div>
            <div className="label-eyebrow mb-1">Advertising · Customer Match</div>
            <h3 className="font-serif text-2xl leading-tight">Google Ads / YouTube</h3>
            <p className="text-xs text-ink-500 mt-1">
              Sync dormant leads to a Google Customer Match audience for re-marketing.
            </p>
          </div>
        </div>
        <span
          data-testid={`google-status-pill-${status}`}
          className="seg-pill flex-shrink-0"
          style={{ background: toneStyle.bg, color: toneStyle.color }}
        >
          {meta.label}
        </span>
      </div>

      <div className="p-6 space-y-5">
        {/* State: disconnected */}
        {status === "disconnected" && (
          <div data-testid="google-state-disconnected">
            <p className="text-sm text-ink-700 mb-5 leading-relaxed">
              Connect your Google Ads account to automatically add students who transition to <strong>Cold</strong> or <strong>Lost</strong> into a
              Customer Match audience. Nothing is sent until you complete the configuration below.
            </p>
            <button
              onClick={startConnect}
              data-testid="google-connect-btn"
              className="btn-primary flex items-center gap-2"
            >
              <Link2 className="w-4 h-4" strokeWidth={1.5} />
              Connect Google Ads
            </button>
          </div>
        )}

        {/* State: connected_pending_config */}
        {status === "connected_pending_config" && (
          <div data-testid="google-state-pending-config" className="space-y-5">
            <div
              className="border rounded-md p-3 text-sm flex items-start gap-2"
              style={{ borderColor: "#17724544", background: "#E2F3E944", color: "#177245" }}
            >
              <CheckCircle2 className="w-4 h-4 mt-0.5 flex-shrink-0" strokeWidth={1.5} />
              <span>
                Google account linked as <strong data-testid="google-connected-email">{ga.connected_email || "unknown"}</strong>.
                Now enter your ads account details.
              </span>
            </div>

            <ConfigForm
              customerId={customerId}
              setCustomerId={setCustomerId}
              loginAccountId={loginAccountId}
              setLoginAccountId={setLoginAccountId}
              userListId={userListId}
              setUserListId={setUserListId}
              showAdvanced={showAdvanced}
              setShowAdvanced={setShowAdvanced}
              tosAccepted={tosAccepted}
              setTosAccepted={setTosAccepted}
            />

            <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
              <button
                onClick={saveConfig}
                disabled={saving}
                className="btn-primary flex items-center gap-2"
                data-testid="google-save-config-btn"
              >
                {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" strokeWidth={1.5} />}
                Save configuration
              </button>
              <button
                onClick={validate}
                disabled={validating}
                className="btn-secondary flex items-center gap-2"
                data-testid="google-validate-btn"
              >
                {validating ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" strokeWidth={1.5} />}
                Validate
              </button>
              <button
                onClick={disconnect}
                disabled={disconnecting}
                className="ml-auto text-sm text-destructive hover:underline flex items-center gap-1"
                data-testid="google-disconnect-btn"
              >
                <Unlink className="w-3.5 h-3.5" /> Disconnect
              </button>
            </div>
          </div>
        )}

        {/* State: connected → summary dashboard */}
        {status === "connected" && (
          <div data-testid="google-state-connected" className="space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
              <SummaryStat label="Account" value={ga.connected_email || "—"} testid="stat-email" />
              <SummaryStat label="Customer ID" value={formatCustomerId(ga.google_customer_id)} testid="stat-customer-id" />
              <SummaryStat label="Audience list" value={ga.user_list_id || "—"} testid="stat-list-id" />
              <SummaryStat
                label="Last sync"
                value={ga.last_sync_at ? new Date(ga.last_sync_at).toLocaleString() : "—"}
                testid="stat-last-sync"
              />
            </div>

            <div className="border-t border-line pt-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <div className="label-eyebrow mb-1">Audit log</div>
                  <h4 className="font-serif text-lg">Last 10 sync jobs</h4>
                </div>
                <button
                  onClick={load}
                  className="text-xs text-ink-700 hover:text-brand flex items-center gap-1"
                  data-testid="google-refresh-jobs"
                >
                  <RefreshCw className="w-3 h-3" /> Refresh
                </button>
              </div>
              {jobs.length === 0 ? (
                <div className="text-sm text-ink-500 py-4 text-center border border-line rounded-md">
                  No sync jobs yet. New Cold/Lost transitions will appear here.
                </div>
              ) : (
                <JobsTable jobs={jobs} />
              )}
            </div>

            {/* Reconciliation Report — trust-building visibility */}
            <ReconciliationReportCard />

            <div className="border-t border-line pt-4 flex flex-wrap items-center gap-2">
              <button onClick={validate} disabled={validating} className="btn-secondary flex items-center gap-2" data-testid="google-validate-btn">
                {validating ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" strokeWidth={1.5} />}
                Validate
              </button>
              <button
                onClick={disconnect}
                disabled={disconnecting}
                className="ml-auto text-sm text-destructive hover:underline flex items-center gap-1"
                data-testid="google-disconnect-btn"
              >
                <Unlink className="w-3.5 h-3.5" /> Disconnect
              </button>
            </div>
          </div>
        )}

        {/* State: reauth_required */}
        {status === "reauth_required" && (
          <div
            data-testid="google-state-reauth"
            className="border rounded-md p-4 flex items-start gap-3"
            style={{ borderColor: "#9A620655", background: "#FEF3D855" }}
          >
            <AlertTriangle className="w-5 h-5 flex-shrink-0" strokeWidth={1.5} style={{ color: "#9A6206" }} />
            <div className="flex-1">
              <p className="text-sm mb-3" style={{ color: "#9A6206" }}>
                Google access has expired or was revoked. Reconnect to resume syncing.
              </p>
              <button onClick={startConnect} data-testid="google-reconnect-btn" className="btn-primary">
                Reconnect Google Ads
              </button>
            </div>
          </div>
        )}

        {/* State: error */}
        {status === "error" && (
          <div
            data-testid="google-state-error"
            className="border rounded-md p-4 flex items-start gap-3"
            style={{ borderColor: "#B3261E55", background: "#FDECEA55" }}
          >
            <XCircle className="w-5 h-5 flex-shrink-0" strokeWidth={1.5} style={{ color: "#B3261E" }} />
            <div className="flex-1">
              <p className="text-sm font-medium mb-1" style={{ color: "#B3261E" }}>
                {ga.last_error?.code || "Connection error"}
              </p>
              <p className="text-sm mb-3 text-ink-700">
                {ga.last_error?.message_safe || "An error occurred. Please retry."}
              </p>
              <button onClick={startConnect} data-testid="google-retry-btn" className="btn-primary">
                Retry connection
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ============================================================
// Reusable sub-components
// ============================================================

function ConfigForm({
  customerId, setCustomerId,
  loginAccountId, setLoginAccountId,
  userListId, setUserListId,
  showAdvanced, setShowAdvanced,
  tosAccepted, setTosAccepted,
}) {
  return (
    <div className="space-y-4">
      {/* Customer ID */}
      <div>
        <label className="block text-sm font-medium text-ink-900 mb-1.5">
          Google Ads Customer ID
        </label>
        <input
          value={formatCustomerId(customerId)}
          onChange={(e) => setCustomerId(e.target.value.replace(/\D/g, ""))}
          placeholder="123-456-7890"
          maxLength={12}
          data-testid="google-customer-id-input"
          className="input-flat font-mono"
          inputMode="numeric"
        />
        <p className="text-xs text-ink-500 mt-1">
          Found in the top right of your Google Ads account. 10 digits.
        </p>
      </div>

      {/* User list ID */}
      <div>
        <label className="block text-sm font-medium text-ink-900 mb-1.5">
          Customer Match audience list ID
        </label>
        <input
          value={userListId}
          onChange={(e) => setUserListId(e.target.value.replace(/\D/g, ""))}
          placeholder="e.g. 123456789"
          data-testid="google-user-list-id-input"
          className="input-flat font-mono"
          inputMode="numeric"
        />
        <p className="text-xs text-ink-500 mt-1">
          Create a Customer Match list in Google Ads first, then paste its numeric ID.
        </p>
      </div>

      {/* Advanced: MCC */}
      <div>
        <button
          type="button"
          onClick={() => setShowAdvanced(!showAdvanced)}
          className="text-xs text-brand hover:underline"
          data-testid="google-toggle-advanced"
        >
          {showAdvanced ? "Hide" : "Show"} advanced (manager / MCC account)
        </button>
        {showAdvanced && (
          <div className="mt-2">
            <input
              value={formatCustomerId(loginAccountId)}
              onChange={(e) => setLoginAccountId(e.target.value.replace(/\D/g, ""))}
              placeholder="Manager (MCC) account ID"
              maxLength={12}
              data-testid="google-login-account-id-input"
              className="input-flat font-mono"
              inputMode="numeric"
            />
            <p className="text-xs text-ink-500 mt-1">
              Only required if you access this ad account through an agency / MCC account.
            </p>
          </div>
        )}
      </div>

      {/* ToS confirmation */}
      <div className="border-t border-line pt-4">
        <label className="flex items-start gap-3 cursor-pointer" data-testid="google-tos-label">
          <input
            type="checkbox"
            checked={tosAccepted}
            onChange={(e) => setTosAccepted(e.target.checked)}
            data-testid="google-tos-checkbox"
            className="mt-1"
          />
          <span className="text-sm text-ink-900">
            I confirm this Google Ads account has accepted the{" "}
            <a
              href="https://support.google.com/adspolicy/answer/6299717"
              target="_blank" rel="noreferrer"
              className="text-brand underline"
            >
              Customer Match Terms of Service
            </a>.
          </span>
        </label>
      </div>
    </div>
  );
}

function SummaryStat({ label, value, testid }) {
  return (
    <div className="border border-line rounded-md p-3" data-testid={testid}>
      <div className="text-[10px] uppercase tracking-[0.15em] text-ink-500 mb-1">{label}</div>
      <div className="text-sm font-medium text-ink-900 truncate" title={value}>{value}</div>
    </div>
  );
}

const JOB_STATUS_STYLES = {
  queued:           { color: "#5B6B7F", bg: "#F4F7FD" },
  running:          { color: "#9A6206", bg: "#FEF3D8" },
  succeeded:        { color: "#177245", bg: "#E2F3E9" },
  failed_retryable: { color: "#9A6206", bg: "#FEF3D8" },
  dead_letter:     { color: "#B3261E", bg: "#FDECEA" },
  skipped_reauth:  { color: "#5B6B7F", bg: "#F4F7FD" },
};

function JobsTable({ jobs }) {
  return (
    <div className="border border-line rounded-md overflow-x-auto" data-testid="google-jobs-table">
      <table className="w-full text-xs">
        <thead>
          <tr className="bg-surface-alt/60 text-left text-[10px] uppercase tracking-[0.12em] text-ink-500">
            <th className="px-3 py-2">When</th>
            <th className="px-3 py-2">Op</th>
            <th className="px-3 py-2">Trigger</th>
            <th className="px-3 py-2">Members</th>
            <th className="px-3 py-2">Status</th>
            <th className="px-3 py-2">Attempts</th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((j) => {
            const stStyle = JOB_STATUS_STYLES[j.status] || JOB_STATUS_STYLES.queued;
            return (
              <tr key={j.id} className="border-t border-line" data-testid={`google-job-row-${j.id}`}>
                <td className="px-3 py-2 text-ink-700 whitespace-nowrap">
                  {j.created_at ? new Date(j.created_at).toLocaleString() : "—"}
                </td>
                <td className="px-3 py-2 capitalize">{j.op}</td>
                <td className="px-3 py-2 text-ink-500">{j.trigger}</td>
                <td className="px-3 py-2">{j.identifier_count ?? 0}</td>
                <td className="px-3 py-2">
                  <span className="seg-pill" style={{ background: stStyle.bg, color: stStyle.color }}>
                    {j.status.replace("_", " ")}
                  </span>
                </td>
                <td className="px-3 py-2">{j.attempts ?? 0}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// Meta Ads Card — mirror of GoogleAdsCard architecture
// ============================================================

function MetaAdsCard() {
  const [ma, setMa] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [params] = useSearchParams();

  const [adAccountId, setAdAccountId] = useState("");
  const [customAudienceId, setCustomAudienceId] = useState("");
  const [businessId, setBusinessId] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [tosAccepted, setTosAccepted] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/integrations/meta/status");
      setMa(data.meta_ads);
      setAdAccountId(data.meta_ads?.ad_account_id || "");
      setCustomAudienceId(data.meta_ads?.custom_audience_id || "");
      setBusinessId(data.meta_ads?.business_id || "");
      setTosAccepted(!!data.meta_ads?.tos_confirmed);
      if (data.meta_ads?.connection_status === "connected") {
        const { data: jd } = await api.get("/integrations/meta/jobs?limit=10");
        setJobs(jd);
      } else {
        setJobs([]);
      }
    } catch {
      toast.error("Could not load Meta integration status");
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, []);

  useEffect(() => {
    const flag = params.get("meta");
    if (!flag) return;
    const map = {
      configure:       ["success", "Meta account linked. Complete configuration below."],
      denied:          ["error",   "Meta connection was cancelled."],
      state_error:     ["error",   "The connection link expired or was tampered with. Try again."],
      exchange_failed: ["error",   "Meta rejected the authorization. Please retry."],
      no_token:        ["error",   "Meta did not return an access token. Please retry."],
      vault_error:     ["error",   "Internal error securing credentials. Contact support."],
    };
    const entry = map[flag];
    if (entry) toast[entry[0]](entry[1]);
  }, [params]);

  const startConnect = async () => {
    try {
      const { data } = await api.get("/integrations/meta/connect");
      if (data?.authorization_url) window.location.href = data.authorization_url;
      else toast.error("Could not start Meta OAuth. Contact support.");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not start Meta OAuth");
    }
  };

  const saveConfig = async () => {
    if (!tosAccepted) {
      toast.error("You must accept the Meta Custom Audience Terms of Service.");
      return;
    }
    setSaving(true);
    try {
      const { data } = await api.post("/integrations/meta/config", {
        ad_account_id: adAccountId,
        custom_audience_id: customAudienceId || null,
        business_id: businessId || null,
        tos_accepted: tosAccepted,
      });
      toast.success(`Configuration saved (${String(data.status).replace("_", " ")})`);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Save failed");
    } finally { setSaving(false); }
  };

  const validate = async () => {
    setValidating(true);
    try {
      const { data } = await api.post("/integrations/meta/validate");
      toast.success(data.note || "Validation succeeded");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Validation failed");
    } finally { setValidating(false); }
  };

  const disconnect = async () => {
    if (!window.confirm(
      "Disconnect Meta Ads?\n\nSyncing will stop. Your credential will be revoked and deleted. Your Custom Audience and its members remain in your Meta account untouched."
    )) return;
    setDisconnecting(true);
    try {
      await api.post("/integrations/meta/disconnect");
      toast.success("Meta Ads disconnected");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Disconnect failed");
    } finally { setDisconnecting(false); }
  };

  if (loading) return (
    <div className="bg-white border border-line rounded-md p-7" data-testid="meta-card-loading">
      <div className="flex items-center gap-2 text-ink-500">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading…
      </div>
    </div>
  );

  const status = ma?.connection_status || "disconnected";
  const meta = STATUS_META[status] || STATUS_META.disconnected;
  const toneStyle = TONE_STYLES[meta.tone];

  return (
    <div className="bg-white border border-line rounded-md overflow-hidden" data-testid="meta-ads-card">
      <div className="px-6 py-5 border-b border-line flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-md flex items-center justify-center flex-shrink-0" style={{ background: "#E2F3E9" }}>
            <Facebook className="w-5 h-5" strokeWidth={1.5} style={{ color: "#177245" }} />
          </div>
          <div>
            <div className="label-eyebrow mb-1">Advertising · Custom Audiences</div>
            <h3 className="font-serif text-2xl leading-tight">Meta Ads</h3>
            <p className="text-xs text-ink-500 mt-1">
              Sync dormant leads to a Meta Custom Audience for re-marketing.
            </p>
          </div>
        </div>
        <span
          data-testid={`meta-status-pill-${status}`}
          className="seg-pill flex-shrink-0"
          style={{ background: toneStyle.bg, color: toneStyle.color }}
        >
          {meta.label}
        </span>
      </div>

      <div className="p-6 space-y-5">
        {status === "disconnected" && (
          <div data-testid="meta-state-disconnected">
            <p className="text-sm text-ink-700 mb-5 leading-relaxed">
              Connect your Meta Business account so students who transition to <strong>Cold</strong> or <strong>Lost</strong> are added
              to a Facebook / Instagram Custom Audience for re-marketing. Nothing is sent until you complete the configuration.
            </p>
            <button
              onClick={startConnect}
              data-testid="meta-connect-btn"
              className="btn-primary flex items-center gap-2"
            >
              <Link2 className="w-4 h-4" strokeWidth={1.5} />
              Connect Meta Ads
            </button>
          </div>
        )}

        {status === "connected_pending_config" && (
          <div data-testid="meta-state-pending-config" className="space-y-5">
            <div
              className="border rounded-md p-3 text-sm flex items-start gap-2"
              style={{ borderColor: "#17724544", background: "#E2F3E944", color: "#177245" }}
            >
              <CheckCircle2 className="w-4 h-4 mt-0.5 flex-shrink-0" strokeWidth={1.5} />
              <span>
                Meta account linked as <strong data-testid="meta-connected-email">{ma.connected_email || "unknown"}</strong>.
                Now enter your ad account details.
              </span>
            </div>

            <MetaConfigForm
              adAccountId={adAccountId} setAdAccountId={setAdAccountId}
              customAudienceId={customAudienceId} setCustomAudienceId={setCustomAudienceId}
              businessId={businessId} setBusinessId={setBusinessId}
              showAdvanced={showAdvanced} setShowAdvanced={setShowAdvanced}
              tosAccepted={tosAccepted} setTosAccepted={setTosAccepted}
            />

            <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
              <button onClick={saveConfig} disabled={saving} className="btn-primary flex items-center gap-2" data-testid="meta-save-config-btn">
                {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" strokeWidth={1.5} />}
                Save configuration
              </button>
              <button onClick={validate} disabled={validating} className="btn-secondary flex items-center gap-2" data-testid="meta-validate-btn">
                {validating ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" strokeWidth={1.5} />}
                Validate
              </button>
              <button onClick={disconnect} disabled={disconnecting} className="ml-auto text-sm text-destructive hover:underline flex items-center gap-1" data-testid="meta-disconnect-btn">
                <Unlink className="w-3.5 h-3.5" /> Disconnect
              </button>
            </div>
          </div>
        )}

        {status === "connected" && (
          <div data-testid="meta-state-connected" className="space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
              <SummaryStat label="Account" value={ma.connected_email || "—"} testid="meta-stat-email" />
              <SummaryStat label="Ad account" value={ma.ad_account_id ? `act_${ma.ad_account_id}` : "—"} testid="meta-stat-account" />
              <SummaryStat label="Custom audience" value={ma.custom_audience_id || "—"} testid="meta-stat-audience" />
              <SummaryStat
                label="Last sync"
                value={ma.last_sync_at ? new Date(ma.last_sync_at).toLocaleString() : "—"}
                testid="meta-stat-last-sync"
              />
            </div>

            <div className="border-t border-line pt-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <div className="label-eyebrow mb-1">Audit log</div>
                  <h4 className="font-serif text-lg">Last 10 sync jobs</h4>
                </div>
                <button onClick={load} className="text-xs text-ink-700 hover:text-brand flex items-center gap-1" data-testid="meta-refresh-jobs">
                  <RefreshCw className="w-3 h-3" /> Refresh
                </button>
              </div>
              {jobs.length === 0 ? (
                <div className="text-sm text-ink-500 py-4 text-center border border-line rounded-md">
                  No sync jobs yet. New Cold/Lost transitions will appear here.
                </div>
              ) : (
                <JobsTable jobs={jobs} />
              )}
            </div>

            <div className="border-t border-line pt-4 flex flex-wrap items-center gap-2">
              <button onClick={validate} disabled={validating} className="btn-secondary flex items-center gap-2" data-testid="meta-validate-btn">
                {validating ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" strokeWidth={1.5} />}
                Validate
              </button>
              <button onClick={disconnect} disabled={disconnecting} className="ml-auto text-sm text-destructive hover:underline flex items-center gap-1" data-testid="meta-disconnect-btn">
                <Unlink className="w-3.5 h-3.5" /> Disconnect
              </button>
            </div>
          </div>
        )}

        {status === "reauth_required" && (
          <div
            data-testid="meta-state-reauth"
            className="border rounded-md p-4 flex items-start gap-3"
            style={{ borderColor: "#9A620655", background: "#FEF3D855" }}
          >
            <AlertTriangle className="w-5 h-5 flex-shrink-0" strokeWidth={1.5} style={{ color: "#9A6206" }} />
            <div className="flex-1">
              <p className="text-sm mb-3" style={{ color: "#9A6206" }}>
                Meta access has expired or was revoked. Reconnect to resume syncing.
              </p>
              <button onClick={startConnect} data-testid="meta-reconnect-btn" className="btn-primary">
                Reconnect Meta Ads
              </button>
            </div>
          </div>
        )}

        {status === "error" && (
          <div
            data-testid="meta-state-error"
            className="border rounded-md p-4 flex items-start gap-3"
            style={{ borderColor: "#B3261E55", background: "#FDECEA55" }}
          >
            <XCircle className="w-5 h-5 flex-shrink-0" strokeWidth={1.5} style={{ color: "#B3261E" }} />
            <div className="flex-1">
              <p className="text-sm font-medium mb-1" style={{ color: "#B3261E" }}>
                {ma.last_error?.code || "Connection error"}
              </p>
              <p className="text-sm mb-3 text-ink-700">
                {ma.last_error?.message_safe || "An error occurred. Please retry."}
              </p>
              <button onClick={startConnect} data-testid="meta-retry-btn" className="btn-primary">
                Retry connection
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function MetaConfigForm({
  adAccountId, setAdAccountId,
  customAudienceId, setCustomAudienceId,
  businessId, setBusinessId,
  showAdvanced, setShowAdvanced,
  tosAccepted, setTosAccepted,
}) {
  return (
    <div className="space-y-4">
      <div>
        <label className="block text-sm font-medium text-ink-900 mb-1.5">
          Meta Ad Account ID
        </label>
        <div className="flex items-center gap-2">
          <span className="text-xs text-ink-500 font-mono">act_</span>
          <input
            value={adAccountId}
            onChange={(e) => setAdAccountId(e.target.value.replace(/\D/g, ""))}
            placeholder="e.g. 1234567890"
            data-testid="meta-ad-account-id-input"
            className="input-flat font-mono flex-1"
            inputMode="numeric"
          />
        </div>
        <p className="text-xs text-ink-500 mt-1">
          Numeric portion only — the <code>act_</code> prefix is added automatically. Found under Meta Ads Manager → Account Settings.
        </p>
      </div>

      <div>
        <label className="block text-sm font-medium text-ink-900 mb-1.5">
          Custom Audience ID
        </label>
        <input
          value={customAudienceId}
          onChange={(e) => setCustomAudienceId(e.target.value.replace(/\D/g, ""))}
          placeholder="e.g. 987654321"
          data-testid="meta-audience-id-input"
          className="input-flat font-mono"
          inputMode="numeric"
        />
        <p className="text-xs text-ink-500 mt-1">
          Create a &ldquo;Customer list&rdquo; Custom Audience in Meta Ads Manager, then paste its numeric ID here.
        </p>
      </div>

      <div>
        <button
          type="button"
          onClick={() => setShowAdvanced(!showAdvanced)}
          className="text-xs text-brand hover:underline"
          data-testid="meta-toggle-advanced"
        >
          {showAdvanced ? "Hide" : "Show"} advanced (Business Manager)
        </button>
        {showAdvanced && (
          <div className="mt-2">
            <input
              value={businessId}
              onChange={(e) => setBusinessId(e.target.value.replace(/\D/g, ""))}
              placeholder="Meta Business Manager ID"
              data-testid="meta-business-id-input"
              className="input-flat font-mono"
              inputMode="numeric"
            />
            <p className="text-xs text-ink-500 mt-1">
              Optional. Improves audience ownership attribution when your ad account is owned by a Business Manager.
            </p>
          </div>
        )}
      </div>

      <div className="border-t border-line pt-4">
        <label className="flex items-start gap-3 cursor-pointer" data-testid="meta-tos-label">
          <input
            type="checkbox"
            checked={tosAccepted}
            onChange={(e) => setTosAccepted(e.target.checked)}
            data-testid="meta-tos-checkbox"
            className="mt-1"
          />
          <span className="text-sm text-ink-900">
            I confirm this Meta ad account has accepted the{" "}
            <a
              href="https://www.facebook.com/legal/terms/customaudience"
              target="_blank" rel="noreferrer"
              className="text-brand underline"
            >
              Custom Audience Terms of Service
            </a>.
          </span>
        </label>
      </div>
    </div>
  );
}

// ============================================================
// Page
// ============================================================

export default function Settings() {
  const backendUrl = process.env.REACT_APP_BACKEND_URL;

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl" data-testid="settings-integrations-page">
        <div className="label-eyebrow mb-3">Settings</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight mb-2">Integrations</h1>
        <p className="text-ink-700 mb-8 max-w-2xl">
          Connect advertising platforms so dormant Cold / Lost students automatically feed re-marketing audiences.
          Only the ad platform sees hashed identifiers — raw emails and phones never leave this workspace.
        </p>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <GoogleAdsCard backendUrl={backendUrl} />
          <MetaAdsCard />
        </div>

        <div className="mt-6">
          <CurrencySettingsCard />
        </div>

        <div className="mt-6">
          <WebhookEmbedCard />
        </div>
      </div>
    </Layout>
  );
}
