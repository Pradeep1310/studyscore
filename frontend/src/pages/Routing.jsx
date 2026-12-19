import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import { Zap } from "lucide-react";

const STRATEGIES = [
  { key: "least_busy", label: "Least busy", desc: "Assign to the counsellor with the fewest active students." },
  { key: "round_robin", label: "Round robin", desc: "Distribute evenly across all counsellors in sequence." },
  { key: "country_match", label: "Country specialist", desc: "Match by country expertise; otherwise assign to the least busy counsellor." },
];

export default function Routing() {
  const [rule, setRule] = useState(null);
  const [users, setUsers] = useState([]);
  const [countries, setCountries] = useState([]);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);

  const load = async () => {
    const [r, u, c] = await Promise.all([api.get("/routing/rule"), api.get("/team/users"), api.get("/kb/countries")]);
    setRule(r.data); setUsers(u.data.filter((x) => ["counsellor", "staff"].includes(x.role))); setCountries(c.data);
  };
  useEffect(() => { load(); }, []);

  const save = async () => {
    setSaving(true);
    try {
      await api.put("/routing/rule", { strategy: rule.strategy, country_specialists: rule.country_specialists || {} });
      toast.success("Routing rule saved");
    } catch { toast.error("Save failed"); }
    finally { setSaving(false); }
  };

  const runNow = async () => {
    setRunning(true);
    try {
      const { data } = await api.post("/routing/auto-assign-unassigned");
      const strategyLabel = STRATEGIES.find((s) => s.key === data.strategy)?.label || "your routing rule";
      toast.success(data.assigned === 0
        ? "No unassigned students — everyone already has a counsellor."
        : `Auto-assigned ${data.assigned} student${data.assigned === 1 ? "" : "s"} using ${strategyLabel}.`);
    } catch { toast.error("Auto-assign failed"); }
    finally { setRunning(false); }
  };

  if (!rule) return <Layout><div className="p-8 text-ink-500">Loading…</div></Layout>;

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-4xl">
        <div className="label-eyebrow mb-3">Operations · Automation</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight">Lead routing</h1>
        <p className="text-ink-700 mt-2 mb-8">Automatically distribute new students to your counsellors.</p>

        <div className="bg-white border border-line rounded-md p-7 mb-5" data-testid="routing-strategies">
          <h3 className="font-serif text-2xl mb-4">Strategy</h3>
          <div className="space-y-2">
            {STRATEGIES.map((s) => (
              <label key={s.key} className={`flex items-start gap-3 p-3 border rounded-md cursor-pointer ${rule.strategy === s.key ? "border-brand bg-brand/5" : "border-line"}`} data-testid={`strategy-${s.key}`}>
                <input type="radio" name="strategy" checked={rule.strategy === s.key} onChange={() => setRule({ ...rule, strategy: s.key })} className="mt-1" />
                <div>
                  <div className="font-medium text-sm">{s.label}</div>
                  <div className="text-xs text-ink-500">{s.desc}</div>
                </div>
              </label>
            ))}
          </div>
        </div>

        {rule.strategy === "country_match" && (
          <div className="bg-white border border-line rounded-md p-7 mb-5" data-testid="country-specialists">
            <h3 className="font-serif text-2xl mb-4">Country specialists</h3>
            <div className="space-y-2">
              {countries.map((c) => (
                <div key={c.code} className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                  <span className="text-sm">{c.flag} {c.name}</span>
                  <select className="input-flat" value={(rule.country_specialists || {})[c.name] || ""}
                    onChange={(e) => setRule({ ...rule, country_specialists: { ...(rule.country_specialists || {}), [c.name]: e.target.value || undefined } })}>
                    <option value="">— none —</option>
                    {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                  </select>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="flex gap-3">
          <button onClick={save} disabled={saving} className="btn-primary" data-testid="save-rule">{saving ? "Saving…" : "Save rule"}</button>
          <button onClick={runNow} disabled={running} className="btn-ai" data-testid="run-routing"><Zap className="w-4 h-4" /> {running ? "Routing…" : "Auto-assign unassigned now"}</button>
        </div>
      </div>
    </Layout>
  );
}
