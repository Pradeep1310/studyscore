import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { toast } from "sonner";
import { GraduationCap, Mail, Smartphone } from "lucide-react";
import MobileLogin from "../components/MobileLogin";

export default function Login() {
  const { login, loading } = useAuth();
  const nav = useNavigate();
  const [tab, setTab] = useState("email"); // 'email' | 'mobile'
  const [email, setEmail] = useState("owner@globaledu.io");
  const [password, setPassword] = useState("Owner@123");
  const [err, setErr] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      const u = await login(email, password);
      toast.success(`Welcome back, ${u.full_name.split(" ")[0]}`);
      nav(u.role === "super_admin" ? "/admin" : "/dashboard");
    } catch (e) {
      const m = e?.response?.data?.detail || "Login failed";
      setErr(m);
      toast.error(m);
    }
  };

  return (
    <div className="min-h-screen bg-canvas grid lg:grid-cols-2">
      <div className="hidden lg:block relative overflow-hidden border-r border-line">
        <img
          src="https://images.unsplash.com/photo-1592280771190-3e2e4d571952?crop=entropy&cs=srgb&fm=jpg&w=1400&q=85"
          alt="University"
          className="absolute inset-0 w-full h-full object-cover"
        />
        <div className="absolute inset-0 bg-gradient-to-br from-ink-900/55 via-ink-900/25 to-transparent" />
        <div className="relative h-full flex flex-col justify-between p-12 text-white">
          <div className="flex items-center gap-2.5">
            <GraduationCap className="w-7 h-7" strokeWidth={1.5} />
            <span className="font-serif text-xl">Enrol<span className="text-brand-ai">.</span></span>
          </div>
          <div className="max-w-md">
            <div className="label-eyebrow text-white/80 mb-4">Recovery Platform</div>
            <h1 className="font-serif text-5xl leading-[1.05] font-light">
              Turn dormant leads into <em className="text-brand-ai not-italic">enrolled students</em>.
            </h1>
            <p className="mt-5 text-white/80 leading-relaxed">
              AI-assisted counselling, pipeline recovery, and conversion analytics — built for international education agencies.
            </p>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-center p-6 sm:p-8">
        <div className="w-full max-w-md" data-testid="login-container">
          <div className="lg:hidden flex items-center gap-2 mb-6">
            <GraduationCap className="w-6 h-6 text-brand" strokeWidth={1.5} />
            <span className="font-serif text-lg">Enrol<span className="text-brand">.</span></span>
          </div>

          <div className="label-eyebrow mb-3">Sign in</div>
          <h2 className="font-serif text-3xl sm:text-4xl mb-2">Welcome back</h2>
          <p className="text-ink-700 mb-6">Continue your recovery work.</p>

          <div className="flex border-b border-line mb-5" data-testid="login-tabs">
            <button
              type="button"
              onClick={() => setTab("email")}
              data-testid="login-tab-email"
              className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors flex items-center gap-2 ${tab === "email" ? "border-brand text-brand" : "border-transparent text-ink-700 hover:text-ink-900"}`}
            >
              <Mail className="w-4 h-4" strokeWidth={1.5} /> Email
            </button>
            <button
              type="button"
              onClick={() => setTab("mobile")}
              data-testid="login-tab-mobile"
              className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors flex items-center gap-2 ${tab === "mobile" ? "border-brand text-brand" : "border-transparent text-ink-700 hover:text-ink-900"}`}
            >
              <Smartphone className="w-4 h-4" strokeWidth={1.5} /> Mobile
            </button>
          </div>

          {tab === "email" && (
            <form onSubmit={submit} data-testid="login-form">
              <label className="block text-sm font-medium text-ink-900 mb-1.5">Email</label>
              <input
                type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                data-testid="login-email" required className="input-flat mb-4"
                autoComplete="email"
              />

              <label className="block text-sm font-medium text-ink-900 mb-1.5">Password</label>
              <input
                type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                data-testid="login-password" required className="input-flat mb-2"
                autoComplete="current-password"
              />

              {err && <div className="text-sm text-destructive mb-2" data-testid="login-error">{err}</div>}

              <button type="submit" disabled={loading} className="btn-primary w-full mt-4" data-testid="login-submit">
                {loading ? "Signing in…" : "Sign in"}
              </button>
            </form>
          )}

          {tab === "mobile" && <MobileLogin />}

          <div className="mt-6 text-sm text-ink-700">
            New agency? <Link to="/signup" className="text-brand font-medium hover:underline" data-testid="signup-link">Start your free trial →</Link>
          </div>

          <div className="mt-8 p-4 border border-line rounded-sm bg-surface-alt/50">
            <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-2">Demo accounts</div>
            <div className="text-xs text-ink-700 space-y-1 font-mono">
              <div>owner@globaledu.io / Owner@123</div>
              <div>counsellor@globaledu.io / Counsel@123</div>
              <div>admin@enrol.io / Admin@123</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
