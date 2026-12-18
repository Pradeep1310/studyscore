import { useState } from "react";
import { Link, useSearchParams, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import api from "../lib/api";

function Shell({ title, children }) {
  return (
    <main className="max-w-md mx-auto p-8">
      <h1 className="font-serif text-3xl my-4">{title}</h1>
      {children}
      <p className="mt-4 text-sm"><Link to="/login" className="text-brand">← Back to sign in</Link></p>
    </main>
  );
}

export function ForgotPassword() {
  const [email, setEmail] = useState(""); const [done, setDone] = useState(false);
  const submit = async (e) => { e.preventDefault();
    try { await api.post("/auth/forgot-password", { email }); setDone(true); }
    catch { toast.error("Something went wrong. Try again."); } };
  return <Shell title="Forgot password">{done
    ? <p>If that email is registered, a reset link has been sent.</p>
    : <form onSubmit={submit}><input type="email" required value={email}
        onChange={(e) => setEmail(e.target.value)} placeholder="Work email"
        className="input-flat mb-3" data-testid="forgot-email" />
        <button className="btn-primary w-full" data-testid="forgot-submit">Send reset link</button></form>}</Shell>;
}

function TokenPassword({ title, endpoint, field }) {
  const [params] = useSearchParams(); const nav = useNavigate();
  const [pw, setPw] = useState("");
  const submit = async (e) => { e.preventDefault();
    try { await api.post(endpoint, { token: params.get("token") || "", [field]: pw });
      toast.success("Done — sign in with your new password."); nav("/login"); }
    catch (err) { toast.error(err?.response?.data?.detail || "Invalid or expired link."); } };
  return <Shell title={title}><form onSubmit={submit}>
    <input type="password" required minLength={8} value={pw}
      onChange={(e) => setPw(e.target.value)} placeholder="New password (min 8 characters)"
      className="input-flat mb-3" data-testid="token-password" />
    <button className="btn-primary w-full" data-testid="token-submit">Set password</button></form></Shell>;
}

export const ResetPassword = () => <TokenPassword title="Reset password" endpoint="/auth/reset-password" field="new_password" />;
export const AcceptInvite = () => <TokenPassword title="Accept invite" endpoint="/auth/accept-invite" field="password" />;
