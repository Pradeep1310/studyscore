import { useEffect, useState } from "react";
import { Copy, Check, Link2, AlertTriangle } from "lucide-react";
import api from "../lib/api";
import { toast } from "sonner";

export default function WebhookEmbedCard() {
  const [snippet, setSnippet] = useState(null);
  const [loading, setLoading] = useState(true);
  const [copiedField, setCopiedField] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    (async () => {
      try {
        const { data } = await api.get("/integrations/webhook-embed");
        setSnippet(data);
      } catch (e) {
        setError("We could not load your website form link. Refresh, or contact support if it keeps happening.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const copy = async (label, text) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedField(label);
      toast.success(`${label} copied`);
      setTimeout(() => setCopiedField(null), 1500);
    } catch {
      toast.error("Could not copy — select and copy manually");
    }
  };

  if (loading) {
    return (
      <div className="bg-white border border-line rounded-md p-7" data-testid="webhook-embed-loading">
        <div className="text-sm text-ink-500">Loading your website form link…</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-white border border-line rounded-md p-7 flex items-start gap-3" data-testid="webhook-embed-error">
        <AlertTriangle className="w-5 h-5 text-destructive" strokeWidth={1.5} />
        <div>
          <div className="label-eyebrow mb-1">Public lead intake</div>
          <h3 className="font-serif text-xl">Website form link unavailable</h3>
          <p className="text-sm text-ink-500 mt-1">{error}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-white border border-line rounded-md p-7" data-testid="webhook-embed-card">
      <div className="flex items-start gap-3 mb-5">
        <div className="w-10 h-10 rounded-md flex items-center justify-center flex-shrink-0" style={{ background: "#FEF3D8" }}>
          <Link2 className="w-5 h-5" strokeWidth={1.5} style={{ color: "#9A6206" }} />
        </div>
        <div className="flex-1">
          <div className="label-eyebrow mb-1">Public lead intake</div>
          <h3 className="font-serif text-2xl leading-tight">Get website enquiries straight into EnrolPulse</h3>
          <p className="text-sm text-ink-500 mt-1 leading-relaxed">
            Share the link below with whoever manages your agency website and ask them to connect your
            enquiry form to it. Every new enquiry then lands in EnrolPulse automatically, assigned to a
            counsellor — no copying from email or spreadsheets. Repeat enquiries from the same student
            are merged, not duplicated.
          </p>
        </div>
      </div>

      <div className="space-y-4">
        <div>
          <div className="flex items-center justify-between mb-1">
            <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Link for your website person</label>
            <button
              onClick={() => copy("Website form link", snippet.endpoint)}
              className="text-xs text-brand hover:underline flex items-center gap-1"
              data-testid="webhook-copy-endpoint"
            >
              {copiedField === "Website form link" ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
              {copiedField === "Website form link" ? "Copied" : "Copy"}
            </button>
          </div>
          <code
            className="block bg-canvas border border-line rounded-md p-3 font-mono text-xs text-ink-900 break-all"
            data-testid="webhook-endpoint-url"
          >
            {snippet.endpoint}
          </code>
        </div>

        <details className="border-t border-line pt-3">
          <summary className="text-xs font-medium text-ink-700 cursor-pointer">
            For your website developer (technical details)
          </summary>
          <div className="mt-3">
          <div className="flex items-center justify-between mb-1">
            <label className="text-[11px] uppercase tracking-[0.15em] text-ink-500">Example request (curl)</label>
            <button
              onClick={() => copy("Example curl", snippet.example_curl)}
              className="text-xs text-brand hover:underline flex items-center gap-1"
              data-testid="webhook-copy-curl"
            >
              {copiedField === "Example curl" ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
              {copiedField === "Example curl" ? "Copied" : "Copy"}
            </button>
          </div>
          <pre
            className="bg-canvas border border-line rounded-md p-3 font-mono text-xs text-ink-900 overflow-x-auto whitespace-pre"
            data-testid="webhook-example-curl"
          >
{snippet.example_curl}
          </pre>

          <p className="text-xs text-ink-500 leading-relaxed mt-3">
            Send a POST with JSON fields: <code>full_name</code> (required), <code>email</code>, <code>phone</code>, <code>country_interest</code>,
            <code>course_interest</code>, <code>budget_usd</code>, <code>notes</code>, <code>source</code>. Add a hidden <code>website</code> field
            for automatic bot filtering. Limit: 60 enquiries/hour.
          </p>
          </div>
        </details>
      </div>
    </div>
  );
}
