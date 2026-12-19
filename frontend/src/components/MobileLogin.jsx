import { useState } from "react";
import api from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { MessageCircle, Phone, ArrowLeft } from "lucide-react";

export default function MobileLogin() {
  const nav = useNavigate();
  const { refreshFromToken } = useAuth();
  const [phone, setPhone] = useState("+91");
  const [code, setCode] = useState("");
  const [step, setStep] = useState("phone"); // 'phone' | 'code'
  const [channel, setChannel] = useState("whatsapp");
  const [sending, setSending] = useState(false);
  const [verifying, setVerifying] = useState(false);

  const sendOTP = async (ch) => {
    setSending(true);
    setChannel(ch);
    try {
      await api.post("/auth/otp/send", { phone, channel: ch });
      toast.success(`OTP sent via ${ch === "whatsapp" ? "WhatsApp" : "SMS"}`);
      setStep("code");
    } catch (e) {
      toast.error(e?.response?.data?.detail || `Could not send via ${ch}`);
    } finally { setSending(false); }
  };

  const verifyOTP = async () => {
    setVerifying(true);
    try {
      const { data } = await api.post("/auth/otp/verify", { phone, code });
      localStorage.setItem("erp_token", data.token);
      localStorage.setItem("erp_user", JSON.stringify(data.user));
      await refreshFromToken();
      toast.success(`Welcome, ${data.user.full_name.split(" ")[0]}`);
      nav(data.user.role === "super_admin" ? "/admin" : "/dashboard");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Invalid code");
    } finally { setVerifying(false); }
  };

  if (step === "phone") {
    return (
      <div data-testid="mobile-login-step-phone">
        <label className="block text-sm font-medium text-ink-900 mb-1.5">Mobile number</label>
        <input
          type="tel"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="+91 9876543210"
          data-testid="mobile-phone-input"
          className="input-flat mb-4"
          autoComplete="tel"
        />

        <div className="text-xs text-ink-500 mb-3 uppercase tracking-wide">Send OTP via</div>
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => sendOTP("whatsapp")}
            disabled={sending}
            data-testid="mobile-send-whatsapp"
            className="border border-line rounded-md py-3 px-3 text-sm font-medium hover:border-brand hover:bg-brand/5 transition-colors flex items-center justify-center gap-2 disabled:opacity-50"
          >
            <MessageCircle className="w-4 h-4" strokeWidth={1.5} />
            WhatsApp
          </button>
          <button
            type="button"
            onClick={() => sendOTP("sms")}
            disabled={sending}
            data-testid="mobile-send-sms"
            className="border border-line rounded-md py-3 px-3 text-sm font-medium hover:border-brand hover:bg-brand/5 transition-colors flex items-center justify-center gap-2 disabled:opacity-50"
          >
            <Phone className="w-4 h-4" strokeWidth={1.5} />
            SMS
          </button>
        </div>

        {sending && <div className="text-xs text-ink-500 mt-3">Sending {channel}…</div>}
      </div>
    );
  }

  return (
    <div data-testid="mobile-login-step-code">
      <button
        type="button"
        onClick={() => { setStep("phone"); setCode(""); }}
        className="text-sm text-ink-500 hover:text-ink-900 flex items-center gap-1.5 mb-3"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Change number
      </button>

      <p className="text-sm text-ink-700 mb-3">
        We sent a 6-digit code to <strong>{phone}</strong> via {channel === "whatsapp" ? "WhatsApp" : "SMS"}.
      </p>

      <label className="block text-sm font-medium text-ink-900 mb-1.5">Verification code</label>
      <input
        type="text"
        inputMode="numeric"
        maxLength={6}
        value={code}
        onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
        placeholder="123456"
        autoComplete="one-time-code"
        data-testid="mobile-otp-input"
        className="input-flat mb-3 text-center text-2xl tracking-[0.4em] font-mono"
      />

      <button
        type="button"
        onClick={verifyOTP}
        disabled={verifying || code.length !== 6}
        data-testid="mobile-verify-btn"
        className="btn-primary w-full"
      >
        {verifying ? "Verifying…" : "Verify & sign in"}
      </button>

      <button
        type="button"
        onClick={() => sendOTP(channel)}
        disabled={sending}
        className="text-sm text-brand mt-3 w-full text-center hover:underline"
      >
        Resend code
      </button>
    </div>
  );
}
