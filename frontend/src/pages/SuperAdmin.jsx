import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { Building2, Users, GraduationCap, TrendingUp } from "lucide-react";

function Metric({ label, value, icon: Icon }) {
  return (
    <div className="bg-white border border-line rounded-md p-6">
      <div className="flex items-center justify-between mb-3">
        <div className="label-eyebrow">{label}</div>
        <Icon className="w-4 h-4 text-brand-ai" strokeWidth={1.5} />
      </div>
      <div className="font-serif text-5xl font-bold tracking-tight">{value}</div>
    </div>
  );
}

export default function SuperAdmin() {
  const [agencies, setAgencies] = useState([]);
  const [stats, setStats] = useState(null);

  useEffect(() => {
    Promise.all([
      api.get("/admin/agencies").then((r) => setAgencies(r.data)),
      api.get("/admin/platform-stats").then((r) => setStats(r.data)),
    ]);
  }, []);

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="label-eyebrow mb-3">Platform · Super Admin</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight mb-2">All agencies</h1>
        <p className="text-ink-700 mb-8">Manage tenants, plans, and platform-wide metrics.</p>

        {stats && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-10">
            <Metric label="Agencies" value={stats.total_agencies} icon={Building2} />
            <Metric label="Users" value={stats.total_users} icon={Users} />
            <Metric label="Students" value={stats.total_students} icon={GraduationCap} />
            <Metric label="Enrolled" value={stats.enrolled_students} icon={TrendingUp} />
          </div>
        )}

        <div className="bg-white border border-line rounded-md overflow-x-auto" data-testid="agencies-table">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-surface-alt/60 text-left text-xs uppercase tracking-[0.12em] text-ink-500">
                <th className="px-5 py-3">Agency</th>
                <th className="px-5 py-3">Plan</th>
                <th className="px-5 py-3">Users</th>
                <th className="px-5 py-3">Students</th>
                <th className="px-5 py-3">Created</th>
              </tr>
            </thead>
            <tbody>
              {agencies.map((a) => (
                <tr key={a.id} className="border-t border-line" data-testid={`agency-row-${a.id}`}>
                  <td className="px-5 py-4 font-medium">{a.name}</td>
                  <td className="px-5 py-4"><span className="seg-pill" style={{ background: "#FDECEA", color: "#B3261E" }}>{a.plan}</span></td>
                  <td className="px-5 py-4">{a.user_count}</td>
                  <td className="px-5 py-4">{a.student_count}</td>
                  <td className="px-5 py-4 text-ink-700">{new Date(a.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
              {agencies.length === 0 && <tr><td colSpan={5} className="px-5 py-10 text-center text-ink-500">No agencies yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </Layout>
  );
}
