import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { ArrowLeft } from "lucide-react";

export default function CountryDetail() {
  const { code } = useParams();
  const nav = useNavigate();
  const [data, setData] = useState(null);

  useEffect(() => { api.get(`/kb/countries/${code}`).then((r) => setData(r.data)); }, [code]);
  if (!data) return <Layout><div className="p-8 text-ink-500">Loading…</div></Layout>;
  const c = data.country;

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-8 max-w-7xl">
        <button onClick={() => nav("/countries")} className="text-sm text-ink-500 hover:text-ink-900 flex items-center gap-1.5 mb-6">
          <ArrowLeft className="w-4 h-4" /> All countries
        </button>

        <div className="flex items-start gap-5 mb-8">
          <span className="text-6xl">{c.flag}</span>
          <div>
            <div className="label-eyebrow mb-2">Destination</div>
            <h1 className="font-serif text-5xl font-bold tracking-tight">{c.name}</h1>
            <p className="text-ink-700 mt-2 max-w-3xl">{c.key_facts}</p>
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-10">
          {[
            ["Avg Tuition", `$${c.avg_tuition_usd.toLocaleString()}/yr`],
            ["Visa", c.visa_type],
            ["Visa Fee", `$${c.visa_fee_usd}`],
            ["PSW Duration", `${c.psw_months} months`],
            ["Work / Week", `${c.work_hours_per_week} hrs`],
            ["IELTS Min", c.ielts_min],
            ["Currency", c.currency],
            ["Intakes", c.intakes.join(", ")],
          ].map(([k, v]) => (
            <div key={k} className="bg-white border border-line p-4 rounded-md">
              <div className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-1">{k}</div>
              <div className="font-medium text-sm">{v}</div>
            </div>
          ))}
        </div>

        <div className="mb-10">
          <h3 className="font-serif text-2xl mb-3">Scholarships</h3>
          <div className="flex flex-wrap gap-2">
            {c.scholarships.map((s) => <span key={s} className="seg-pill" style={{ background: "#FEF3D8", color: "#9A6206" }}>{s}</span>)}
          </div>
        </div>

        <h3 className="font-serif text-2xl mb-3">Universities in {c.name}</h3>
        <div className="bg-white border border-line rounded-md overflow-x-auto" data-testid="universities-table">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                <th className="px-5 py-3">University</th>
                <th className="px-5 py-3">Course</th>
                <th className="px-5 py-3">Tuition</th>
                <th className="px-5 py-3">Intakes</th>
                <th className="px-5 py-3">Deadline</th>
                <th className="px-5 py-3">Commission</th>
              </tr>
            </thead>
            <tbody>
              {data.universities.map((u) => (
                <tr key={u.id} className="border-t border-line">
                  <td className="px-5 py-3 font-medium">{u.name} <span className="text-xs text-ink-500">· {u.city}</span></td>
                  <td className="px-5 py-3">{u.course}</td>
                  <td className="px-5 py-3">${u.tuition_usd.toLocaleString()}</td>
                  <td className="px-5 py-3 text-xs">{u.intakes.join(", ")}</td>
                  <td className="px-5 py-3 text-xs">{u.deadline}</td>
                  <td className="px-5 py-3 text-brand">{u.commission_pct}%</td>
                </tr>
              ))}
              {data.universities.length === 0 && <tr><td colSpan={6} className="px-5 py-8 text-center text-ink-500">No universities seeded yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </Layout>
  );
}
