import { useState } from "react";
import api from "../lib/api";
import { toast } from "sonner";
import { AlertTriangle, X } from "lucide-react";

/**
 * Reusable destructive confirm dialog for clearing a whole collection.
 * Props:
 *   open, onClose, onCleared,
 *   endpoint: DELETE URL (e.g. "/admin/destinations/all")
 *   collectionLabel: "destinations" / "re-routing rules" / "university shortlists"
 *   warning: extra warning text (e.g. about FK references)
 *   testIdPrefix
 */
export default function ClearAllConfirm({ open, onClose, onCleared, endpoint, collectionLabel, warning, testIdPrefix }) {
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);

  if (!open) return null;

  const exact = `clear ${collectionLabel}`;
  const canClear = confirm.trim().toLowerCase() === exact.toLowerCase();

  const submit = async () => {
    if (!canClear) return;
    setBusy(true);
    try {
      const { data } = await api.delete(endpoint);
      toast.success(`Deleted ${data.deleted} row${data.deleted === 1 ? "" : "s"}`);
      onCleared();
      onClose();
      setConfirm("");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Clear failed");
    } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid={`${testIdPrefix}-modal`}>
      <div className="bg-white border border-line rounded-md w-full max-w-md p-6">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-destructive" />
            <div className="label-eyebrow" style={{ color: "#B3261E" }}>Destructive action</div>
          </div>
          <button onClick={() => { setConfirm(""); onClose(); }} className="text-ink-500 hover:text-ink-900">
            <X className="w-5 h-5" />
          </button>
        </div>
        <h3 className="font-serif text-2xl mb-2">Clear all {collectionLabel}?</h3>
        <p className="text-sm text-ink-700 mb-3">
          This deletes every row in the <strong>{collectionLabel}</strong> collection. It cannot be undone.
        </p>
        {warning && (
          <div className="border border-destructive/30 bg-destructive/5 rounded-md p-3 mb-4 text-xs text-destructive">
            {warning}
          </div>
        )}
        <label className="block text-sm font-medium text-ink-900 mb-1.5">
          Type <code className="bg-surface-alt/60 px-1.5 py-0.5 rounded-md font-mono">{exact}</code> to confirm
        </label>
        <input
          type="text"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          className="input-flat mb-4"
          data-testid={`${testIdPrefix}-input`}
          placeholder={exact}
          autoFocus
        />
        <div className="flex justify-end gap-2">
          <button onClick={() => { setConfirm(""); onClose(); }} className="btn-secondary">Cancel</button>
          <button
            onClick={submit}
            disabled={!canClear || busy}
            className="bg-destructive text-white hover:bg-destructive/90 rounded-md px-5 py-2.5 font-medium transition-colors disabled:opacity-50"
            data-testid={`${testIdPrefix}-confirm`}
          >
            {busy ? "Clearing…" : `Clear ${collectionLabel}`}
          </button>
        </div>
      </div>
    </div>
  );
}
