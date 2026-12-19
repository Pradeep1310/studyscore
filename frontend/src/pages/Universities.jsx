import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { Search } from "lucide-react";

export default function Universities() {
  const [list, setList] = useState([]);
  const [countries, setCountries] = useState([]);
  const [search, setSearch] = useState("");
  const [country, setCountry] = useState("");

  const load = async () => {
    const q = {}; if (search) q.search = search; if (country) q.country = country;
    const { data } = await api.get("/kb/universities", { params: q });
    setList(data);
  };
  useEffect(() => {
    api.get("/kb/countries").then((r) => setCountries(r.data));
  }, []);
  useEffect(() => {
    const t = setTimeout(load, 200);
    return () => clearTimeout(t);
  // eslint-disable-next-line
  }, [search, country]);

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="label-eyebrow mb-3">Knowledge Base</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight">University directory</h1>
        <p className="text-ink-700 mt-2 mb-6">Search by program, country, or institution.</p>

        <div className="flex flex-wrap items-center gap-3 mb-5">
          <div className="relative">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-ink-500" />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="MSc Data Science…" className="input-flat pl-9 w-72" data-testid="uni-search" />
          </div>
          <select value={country} onChange={(e) => setCountry(e.target.value)} className="input-flat w-auto" data-testid="uni-country">
            <option value="">All countries</option>
            {countries.map((c) => <option key={c.code} value={c.code}>{c.flag} {c.name}</option>)}
          </select>
          <span className="text-sm text-ink-500 ml-auto">{list.length} programs</span>
        </div>

        <div className="bg-white border border-line rounded-md overflow-x-auto" data-testid="universities-list">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                <th className="px-5 py-3">University</th>
                <th className="px-5 py-3">Course</th>
                <th className="px-5 py-3">Country</th>
                <th className="px-5 py-3">Tuition</th>
                <th className="px-5 py-3">Intakes</th>
                <th className="px-5 py-3">Deadline</th>
                <th className="px-5 py-3">Commission</th>
              </tr>
            </thead>
            <tbody>
              {list.map((u) => (
                <tr key={u.id} className="border-t border-line">
                  <td className="px-5 py-3 font-medium">{u.name} <span className="text-xs text-ink-500">· {u.city}</span></td>
                  <td className="px-5 py-3">{u.course}</td>
                  <td className="px-5 py-3">{u.country_code}</td>
                  <td className="px-5 py-3">${u.tuition_usd.toLocaleString()}</td>
                  <td className="px-5 py-3 text-xs">{u.intakes.join(", ")}</td>
                  <td className="px-5 py-3 text-xs">{u.deadline}</td>
                  <td className="px-5 py-3 text-brand">{u.commission_pct}%</td>
                </tr>
              ))}
              {list.length === 0 && <tr><td colSpan={7} className="px-5 py-8 text-center text-ink-500">No matches.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </Layout>
  );
}
