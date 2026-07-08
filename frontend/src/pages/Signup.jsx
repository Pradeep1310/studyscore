import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { toast } from "sonner";

export default function Signup() {
  const { signup, loading } = useAuth();
  const nav = useNavigate();
  const [form, setForm] = useState({ agency_name: "", full_name: "", email: "", password: "" });
  const [err, setErr] = useState("");

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      await signup(form);
      toast.success("Agency created. Welcome aboard!");
      nav("/dashboard");
    } catch (e) {
      const m = e?.response?.data?.detail || "Signup failed";
      setErr(m); toast.error(m);
    }
  };

  return (
    <div className="min-h-screen bg-canvas flex items-center justify-center p-6">
      <form onSubmit={submit} className="w-full max-w-md card-flat p-8" data-testid="signup-form">
        <div className="label-eyebrow mb-3">Start your free trial</div>
        <h2 className="font-serif text-4xl mb-2">Create your agency</h2>
        <p className="text-ink-700 mb-7">Multi-tenant, isolated, secure.</p>

        <label className="block text-sm font-medium mb-1.5">Agency name</label>
        <input className="input-flat mb-4" value={form.agency_name} onChange={set("agency_name")} required data-testid="signup-agency" />

        <label className="block text-sm font-medium mb-1.5">Your full name</label>
        <input className="input-flat mb-4" value={form.full_name} onChange={set("full_name")} required data-testid="signup-name" />

        <label className="block text-sm font-medium mb-1.5">Email</label>
        <input type="email" className="input-flat mb-4" value={form.email} onChange={set("email")} required data-testid="signup-email" />

        <label className="block text-sm font-medium mb-1.5">Password</label>
        <input type="password" className="input-flat mb-2" value={form.password} onChange={set("password")} required minLength={6} data-testid="signup-password" />

        {err && <div className="text-sm text-destructive mb-2" data-testid="signup-error">{err}</div>}

        <button disabled={loading} className="btn-primary w-full mt-4" data-testid="signup-submit">
          {loading ? "Creating…" : "Create agency"}
        </button>

        <div className="mt-6 text-sm text-ink-700 text-center">
          Already have an account? <Link to="/login" className="text-brand font-medium hover:underline">Sign in</Link>
        </div>
      </form>
    </div>
  );
}
