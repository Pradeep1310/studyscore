import { useEffect, useState } from "react";
import api from "../lib/api";
import { useAuth } from "../lib/auth";
import Layout from "../components/Layout";
import { TrendingUp, Users, Flame, Sparkles } from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
  Cell,
} from "recharts";

const money = (n, currency = "INR", locale = "en-IN") => {
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency", currency, maximumFractionDigits: 0,
    }).format(n || 0);
  } catch {
    return `${currency} ${Math.round(n || 0).toLocaleString(locale)}`;
  }
};

const SEGMENT_META = {
  hot: { label: "Hot", color: "#D64541", desc: "Engaged & ready" },
  warm: { label: "Warm", color: "#E8A13D", desc: "Active conversation" },
  cold: { label: "Cold", color: "#305EFF", desc: "Dormant — needs revival" },
  lost: { label: "Lost", color: "#94A3B8", desc: "Disengaged" },
};

const STAGE_LABEL = {
  inquiry: "Inquiry",
  shortlisting: "Shortlisting",
  applying: "Applying",
  offer: "Offer",
  visa: "Visa",
  enrolled: "Enrolled",
};

function useIsNarrowScreen() {
  const [isNarrow, setIsNarrow] = useState(
    typeof window !== "undefined" ? window.innerWidth < 640 : false
  );

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 639px)");
    const handler = (e) => setIsNarrow(e.matches);

    mq.addEventListener("change", handler);

    return () => mq.removeEventListener("change", handler);
  }, []);

  return isNarrow;
}

function Metric({ label, value, sub, accent = "#305EFF", testid }) {
  return (
    <div
      className="bg-white border border-line p-6 rounded-md relative overflow-hidden"
      data-testid={testid}
    >
      <div
        className="absolute left-0 top-0 bottom-0 w-[3px]"
        style={{ backgroundColor: accent }}
      />

      <div className="label-eyebrow mb-3" style={{ color: accent }}>
        {label}
      </div>

      <div className="font-serif text-4xl sm:text-5xl font-bold tracking-tight text-ink-900 tracking-tight leading-none">
        {value}
      </div>

      {sub && <div className="text-sm text-ink-500 mt-3">{sub}</div>}
    </div>
  );
}

function FunnelChart({ funnel }) {
  const isNarrow = useIsNarrowScreen();

  if (isNarrow) {
    return (
      <ResponsiveContainer width="100%" height={Math.max(240, funnel.length * 44)}>
        <BarChart
          data={funnel}
          layout="vertical"
          margin={{ top: 10, right: 20, left: 10, bottom: 10 }}
        >
          <XAxis type="number" hide />

          <YAxis
            type="category"
            dataKey="label"
            stroke="#5B6B7F"
            tick={{ fontSize: 12 }}
            tickLine={false}
            axisLine={false}
            width={90}
          />

          <Tooltip
            cursor={{ fill: "#F4F7FD" }}
            contentStyle={{
              background: "#fff",
              border: "1px solid #E3E9F2",
              borderRadius: 2,
              fontSize: 12,
            }}
          />

          <Bar dataKey="count" radius={[0, 2, 2, 0]}>
            {funnel.map((_, i) => (
              <Cell
                key={i}
                fill={i === funnel.length - 1 ? "#305EFF" : "#5B8CFF"}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={300}>
      <BarChart
        data={funnel}
        margin={{ top: 10, right: 10, left: -10, bottom: 30 }}
      >
        <XAxis
          dataKey="label"
          stroke="#5B6B7F"
          tick={{ fontSize: 11 }}
          tickLine={false}
          axisLine={{ stroke: "#E3E9F2" }}
          interval={0}
          angle={-35}
          textAnchor="end"
          height={50}
        />

        <YAxis
          stroke="#5B6B7F"
          tick={{ fontSize: 11 }}
          tickLine={false}
          axisLine={false}
        />

        <Tooltip
          cursor={{ fill: "#F4F7FD" }}
          contentStyle={{
            background: "#fff",
            border: "1px solid #E3E9F2",
            borderRadius: 2,
            fontSize: 12,
          }}
        />

        <Bar dataKey="count" radius={[2, 2, 0, 0]}>
          {funnel.map((_, i) => (
            <Cell
              key={i}
              fill={i === funnel.length - 1 ? "#305EFF" : "#5B8CFF"}
            />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export default function Dashboard() {
  const { user, tenant } = useAuth();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .get("/analytics/dashboard")
      .then((r) => setData(r.data))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <Layout>
        <div className="p-8 text-ink-500">Loading…</div>
      </Layout>
    );
  }

  if (!data) {
    return (
      <Layout>
        <div className="p-8 text-destructive">Failed to load.</div>
      </Layout>
    );
  }

  const funnel = data.funnel.map((f) => ({
    ...f,
    label: STAGE_LABEL[f.stage],
  }));

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between mb-10">
          <div>
            <div className="label-eyebrow mb-3">
              Overview · {tenant?.name || "Platform"}
            </div>

            <h1 className="font-serif text-4xl sm:text-5xl font-bold tracking-tight leading-none">
              Hello, {user.full_name.split(" ")[0]}.
            </h1>

            <p className="text-ink-700 mt-3 max-w-xl">
              Here is the state of your pipeline — and how much of it is waiting
              to be recovered.
            </p>
          </div>

          <div className="flex items-center gap-2 text-xs text-ink-500">
            <Sparkles
              className="w-3.5 h-3.5 text-brand-ai"
              strokeWidth={1.5}
            />
            AI Counsellor ready
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-10">
          <Metric
            label="Total Students"
            value={data.total_students}
            sub="Across all stages"
            accent="#192839"
            testid="kpi-total"
          />

          <Metric
            label="Dormant Pipeline"
            value={data.dormant_pipeline}
            sub={`${data.by_segment.cold} cold · ${data.by_segment.lost} lost`}
            accent="#2E9E6B"
            testid="kpi-dormant"
          />

          <Metric
            label="Conversion Rate"
            value={`${data.conversion_rate}%`}
            sub={`${data.by_stage.enrolled} enrolled`}
            accent="#E8A13D"
            testid="kpi-conversion"
          />

          <Metric
            label="Revenue Recovered"
            value={money(data.revenue_recovered, data.currency, data.currency_locale)}
            sub={`Estimated at ${money(data.avg_commission_estimate, data.currency, data.currency_locale)} per enrolment — change in Settings`}
            accent="#305EFF"
            testid="kpi-revenue"
          />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
          <div
            className="lg:col-span-2 bg-white border border-line rounded-md p-6"
            data-testid="segments-card"
          >
            <div className="flex items-center justify-between mb-5">
              <div>
                <div className="label-eyebrow mb-1">Lead Segments</div>
                <h3 className="font-serif text-2xl">Where they stand</h3>
              </div>

              <Flame className="w-5 h-5 text-brand" strokeWidth={1.5} />
            </div>

            <div className="space-y-3">
              {Object.entries(data.by_segment).map(([k, v]) => {
                const meta = SEGMENT_META[k];
                const pct = data.total_students
                  ? Math.round((v / data.total_students) * 100)
                  : 0;

                return (
                  <div key={k} data-testid={`segment-${k}`}>
                    <div className="flex items-baseline justify-between mb-1.5">
                      <div className="flex items-center gap-2">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: meta.color }}
                        />
                        <span className="text-sm font-medium">
                          {meta.label}
                        </span>
                        <span className="text-xs text-ink-500">
                          · {meta.desc}
                        </span>
                      </div>

                      <span className="font-serif text-xl">{v}</span>
                    </div>

                    <div className="h-1.5 bg-surface-alt rounded-md overflow-hidden">
                      <div
                        className="h-full transition-all"
                        style={{
                          width: `${pct}%`,
                          backgroundColor: meta.color,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div
            className="lg:col-span-3 bg-white border border-line rounded-md p-6"
            data-testid="funnel-card"
          >
            <div className="flex items-center justify-between mb-5">
              <div>
                <div className="label-eyebrow mb-1">Application Funnel</div>
                <h3 className="font-serif text-2xl">
                  From inquiry to enrolment
                </h3>
              </div>

              <TrendingUp className="w-5 h-5 text-brand" strokeWidth={1.5} />
            </div>

            <FunnelChart funnel={funnel} />
          </div>
        </div>

        <div
          className="mt-10 bg-white border border-line rounded-md p-6 flex flex-col sm:flex-row items-start gap-4"
          data-testid="recovery-cta"
        >
          <div className="w-10 h-10 rounded-md bg-brand/10 flex items-center justify-center flex-shrink-0">
            <Users className="w-5 h-5 text-brand" strokeWidth={1.5} />
          </div>

          <div className="flex-1">
            <h3 className="font-serif text-xl">
              You have{" "}
              <span className="text-brand">
                {data.dormant_pipeline} dormant students
              </span>{" "}
              waiting
            </h3>

            <p className="text-ink-700 text-sm mt-1">
              Open the Students module and use the AI Counsellor to generate
              WhatsApp re-engagement scripts tailored to each student profile.
            </p>
          </div>

          <a
            href="/students?segment=cold"
            className="btn-primary sm:self-center w-full sm:w-auto text-center"
            data-testid="recovery-cta-btn"
          >
            Recover now →
          </a>
        </div>
      </div>
    </Layout>
  );
}
