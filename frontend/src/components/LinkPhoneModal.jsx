import { useState } from "react";
import api from "../lib/api";
import { useAuth } from "../lib/auth";
import { toast } from "sonner";
import { X, MessageCircle, Phone, Smartphone } from "lucide-react";

export default function LinkPhoneModal({ onClose, onLinked }) {
  const { refreshFromToken } = useAuth();
  const [phone, setPhone] = useState("+91");
  const [code, setCode] = useState("");
  const [step, setStep] = useState("phone");
  const [channel, setChannel] = useState("whatsapp");
  const [sending, setSending] = useState(false);
  const [verifying, setVerifying] = useState(false);

  const send = async (ch) => {
    setSending(true); setChannel(ch);
    try {
      await api.post("/auth/phone/link/send", { phone, channel: ch });
      toast.success(`OTP sent via ${ch === "whatsapp" ? "WhatsApp" : "SMS"}`);
      setStep("code");
    } catch (e) { toast.error(e?.response?.data?.detail || "Failed to send"); }
    finally { setSending(false); }
  };

  const confirm = async () => {
    setVerifying(true);
    try {
      await api.post("/auth/phone/link/confirm", { phone, code });
      toast.success("Phone linked. You can now log in with mobile.");
      await refreshFromToken();
      if (onLinked) onLinked();
      onClose();
    } catch (e) { toast.error(e?.response?.data?.detail || "Invalid code"); }
    finally { setVerifying(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-900/40 p-4" data-testid="link-phone-modal">
      <div className="bg-white border border-line rounded-md w-full max-w-md p-6">
        <div className="flex items-center justify-between mb-1">
          <div className="flex items-center gap-2">
            <Smartphone className="w-5 h-5 text-brand" strokeWidth={1.5} />
            <div className="label-eyebrow">Mobile login</div>
          </div>
          <button onClick={onClose} className="text-ink-500 hover:text-ink-900" data-testid="link-phone-close">
            <X className="w-5 h-5" />
          </button>
        </div>
        <h3 className="font-serif text-2xl mb-2">Link your phone</h3>
        <p className="text-sm text-ink-700 mb-5">
          Add a phone number so you can sign in from your mobile with a one-time code. You can still use email + password.
        </p>

        {step === "phone" && (
          <>
            <label className="block text-sm font-medium mb-1.5">Mobile number</label>
            <input
              type="tel" value={phone} onChange={(e) => setPhone(e.target.value)}
              placeholder="+91 9876543210" autoComplete="tel"
              data-testid="link-phone-input"
              className="input-flat mb-4"
            />
            <div className="text-xs text-ink-500 mb-2 uppercase tracking-wide">Send OTP via</div>
            <div className="grid grid-cols-2 gap-2">
              <button
                onClick={() => send("whatsapp")} disabled={sending}
                data-testid="link-send-whatsapp"
                className="border border-line rounded-md py-2.5 text-sm font-medium hover:border-brand hover:bg-brand/5 flex items-center justify-center gap-2 disabled:opacity-50"
              >
                <MessageCircle className="w-4 h-4" strokeWidth={1.5} /> WhatsApp
              </button>
              <button
                onClick={() => send("sms")} disabled={sending}
                data-testid="link-send-sms"
                className="border border-line rounded-md py-2.5 text-sm font-medium hover:border-brand hover:bg-brand/5 flex items-center justify-center gap-2 disabled:opacity-50"
              >
                <Phone className="w-4 h-4" strokeWidth={1.5} /> SMS
              </button>
            </div>
            <button
              onClick={onClose}
              className="w-full text-center text-sm text-ink-500 hover:text-ink-900 mt-5"
              data-testid="link-phone-skip"
            >
              Skip for now
            </button>
          </>
        )}

        {step === "code" && (
          <>
            <p className="text-sm text-ink-700 mb-3">
              We sent a 6-digit code to <strong>{phone}</strong> via {channel === "whatsapp" ? "WhatsApp" : "SMS"}.
            </p>
            <input
              type="text" inputMode="numeric" maxLength={6} value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              placeholder="123456" autoComplete="one-time-code"
              data-testid="link-otp-input"
              className="input-flat mb-3 text-center text-2xl tracking-[0.4em] font-mono"
            />
            <button
              onClick={confirm} disabled={verifying || code.length !== 6}
              className="btn-primary w-full" data-testid="link-confirm-btn"
            >
              {verifying ? "Linking…" : "Confirm & link phone"}
            </button>
            <button
              onClick={() => { setStep("phone"); setCode(""); }}
              className="w-full text-center text-sm text-ink-500 hover:text-ink-900 mt-3"
            >
              Change number
            </button>
          </>
        )}
      </div>
    </div>
  );
}
