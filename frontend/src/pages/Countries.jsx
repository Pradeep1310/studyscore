import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { Globe } from "lucide-react";

export default function Countries() {
  const [list, setList] = useState([]);
  const [loading, setLoading] = useState(true);
  const nav = useNavigate();

  useEffect(() => {
    api.get("/kb/countries").then((r) => setList(r.data)).finally(() => setLoading(false));
  }, []);

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="label-eyebrow mb-3">Knowledge Base</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight">Destination countries</h1>
        <p className="text-ink-700 mt-2 mb-8">Visa, tuition, work rights and scholarships at a glance.</p>

        {loading ? <div className="text-ink-500">Loading…</div> : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4" data-testid="countries-grid">
            {list.map((c) => (
              <button
                key={c.code} onClick={() => nav(`/countries/${c.code}`)}
                data-testid={`country-${c.code}`}
                className="text-left bg-white border border-line rounded-md p-6 hover:border-brand transition-colors"
              >
                <div className="flex items-center justify-between mb-3">
                  <span className="text-3xl">{c.flag}</span>
                  <span className="text-[11px] uppercase tracking-[0.15em] text-ink-500">{c.code}</span>
                </div>
                <h3 className="font-serif text-2xl mb-1">{c.name}</h3>
                <p className="text-sm text-ink-700 line-clamp-2 mb-4">{c.key_facts}</p>
                <div className="grid grid-cols-2 gap-x-2 gap-y-1 text-xs">
                  <div className="text-ink-500">Avg tuition</div>
                  <div className="font-medium">${c.avg_tuition_usd.toLocaleString()}</div>
                  <div className="text-ink-500">PSW</div>
                  <div className="font-medium">{c.psw_months}mo</div>
                  <div className="text-ink-500">Work / week</div>
                  <div className="font-medium">{c.work_hours_per_week}h</div>
                  <div className="text-ink-500">IELTS min</div>
                  <div className="font-medium">{c.ielts_min}</div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </Layout>
  );
}
