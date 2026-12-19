import { useEffect, useState } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import { Coins, Loader2 } from "lucide-react";

// Agency reporting currency. EnrolPulse serves agencies globally, so
// money on the dashboard is shown in the agency's own currency — never
// assumed to be rupees. Commission records keep their contracted
// currency; this setting does not convert them.
export default function CurrencySettingsCard() {
  const [supported, setSupported] = useState([]);
  const [currency, setCurrency] = useState("INR");
  const [estimate, setEstimate] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const { data } = await api.get("/settings/currency");
        setSupported(data.supported || []);
        setCurrency(data.currency || "INR");
        setEstimate(data.estimate_is_default ? "" : String(data.avg_commission_estimate ?? ""));
      } catch {
        toast.error("Could not load currency settings");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const selected = supported.find((c) => c.code === currency);

  const save = async () => {
    setSaving(true);
    try {
      const { data } = await api.put("/settings/currency", {
        currency,
        avg_commission_estimate: estimate === "" ? null : Number(estimate),
      });
      toast.success(`Currency set to ${data.currency}. Dashboard estimates now use it.`);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not save currency settings");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="bg-white border border-line rounded-md p-7" data-testid="currency-settings-loading">
        <div className="flex items-center gap-2 text-ink-500">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading currency settings…
        </div>
      </div>
    );
  }

  return (
    <div className="bg-white border border-line rounded-md p-7" data-testid="currency-settings-card">
      <div className="flex items-start gap-3 mb-5">
        <div className="w-10 h-10 rounded-md flex items-center justify-center flex-shrink-0" style={{ background: "#EAF0FF" }}>
          <Coins className="w-5 h-5" strokeWidth={1.5} style={{ color: "#305EFF" }} />
        </div>
        <div>
          <div className="label-eyebrow mb-1">Agency settings</div>
          <h3 className="font-serif text-2xl leading-tight">Your currency</h3>
          <p className="text-sm text-ink-500 mt-1 leading-relaxed">
            Dashboard money estimates are shown in your agency's currency.
            Commission records always keep the currency they were agreed in —
            changing this never converts them.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <label className="block">
          <span className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Currency</span>
          <select
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
            className="mt-1 w-full border border-line rounded-md px-3 py-2.5 text-sm bg-white"
            data-testid="currency-select"
          >
            {supported.map((c) => (
              <option key={c.code} value={c.code}>{c.code} — {c.label}</option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="text-[11px] uppercase tracking-[0.15em] text-ink-500">
            Average commission per enrolment ({currency})
          </span>
          <input
            type="number"
            min="1"
            value={estimate}
            onChange={(e) => setEstimate(e.target.value)}
            placeholder={selected ? `Default ${selected.default_estimate.toLocaleString(selected.locale)}` : ""}
            className="mt-1 w-full border border-line rounded-md px-3 py-2.5 text-sm"
            data-testid="currency-estimate-input"
          />
          <span className="text-xs text-ink-500 mt-1 block">
            Used only for the Revenue Recovered estimate. Leave blank for the default.
          </span>
        </label>
      </div>

      <button
        onClick={save}
        disabled={saving}
        className="btn-primary mt-5 flex items-center gap-2"
        data-testid="currency-save-btn"
      >
        {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
        Save currency
      </button>
    </div>
  );
}
