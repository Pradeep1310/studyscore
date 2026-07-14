import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "../lib/api";
import Layout from "../components/Layout";
import { toast } from "sonner";
import { LayoutGrid, List } from "lucide-react";

const SEG_COLS = [
  { key: "hot",  label: "Hot",  tint: "#FCE3DC", text: "#A8351E" },
  { key: "warm", label: "Warm", tint: "#FBE8D2", text: "#8A4E18" },
  { key: "cold", label: "Cold", tint: "#DCE7E2", text: "#3C5A4F" },
  { key: "lost", label: "Lost", tint: "#E8E6E2", text: "#605C56" },
];
const STAGE_COLS = [
  { key: "inquiry", label: "Inquiry" },
  { key: "shortlisting", label: "Shortlisting" },
  { key: "applying", label: "Applying" },
  { key: "offer", label: "Offer" },
  { key: "visa", label: "Visa" },
  { key: "enrolled", label: "Enrolled" },
].map((c) => ({ ...c, tint: "#F1EFEA", text: "#5C5853" }));

export default function Kanban() {
  const [students, setStudents] = useState([]);
  const [dimension, setDimension] = useState("segment");
  const [loading, setLoading] = useState(true);
  const [dragId, setDragId] = useState(null);
  const nav = useNavigate();

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/students");
      setStudents(data);
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);

  const columns = dimension === "segment" ? SEG_COLS : STAGE_COLS;

  const onDrop = async (colKey, e) => {
    e.preventDefault();
    const id = e.dataTransfer.getData("text/plain") || dragId;
    if (!id) return;
    const stu = students.find((s) => s.id === id);
    if (!stu || stu[dimension] === colKey) return;
    // optimistic
    setStudents((prev) => prev.map((s) => s.id === id ? { ...s, [dimension]: colKey } : s));
    try {
      await api.post("/kanban/move", { student_id: id, dimension, value: colKey });
      toast.success(`Moved to ${colKey}`);
    } catch {
      toast.error("Move failed"); load();
    }
  };

  const grouped = columns.map((c) => ({
    ...c,
    items: students.filter((s) => s[dimension] === c.key),
  }));

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between mb-8">
          <div>
            <div className="label-eyebrow mb-3">Pipeline · Board</div>
            <h1 className="font-serif text-4xl sm:text-5xl font-light">Kanban</h1>
            <p className="text-ink-700 mt-2">Drag students to update their {dimension}.</p>
          </div>
          <div className="flex items-center border border-line rounded-sm overflow-hidden self-start sm:self-auto">
            <button
              onClick={() => setDimension("segment")}
              data-testid="kanban-toggle-segment"
              className={`px-4 py-2 text-sm flex items-center gap-1.5 ${dimension === "segment" ? "bg-brand text-white" : "bg-white text-ink-700 hover:bg-surface-alt"}`}
            >
              <LayoutGrid className="w-3.5 h-3.5" strokeWidth={1.5} /> Segment
            </button>
            <button
              onClick={() => setDimension("stage")}
              data-testid="kanban-toggle-stage"
              className={`px-4 py-2 text-sm flex items-center gap-1.5 ${dimension === "stage" ? "bg-brand text-white" : "bg-white text-ink-700 hover:bg-surface-alt"}`}
            >
              <List className="w-3.5 h-3.5" strokeWidth={1.5} /> Stage
            </button>
          </div>
        </div>

        {loading ? (
          <div className="text-ink-500">Loading…</div>
        ) : (
          <div className={`grid gap-4 ${dimension === "segment" ? "grid-cols-1 md:grid-cols-2 lg:grid-cols-4" : "grid-cols-2 md:grid-cols-3 lg:grid-cols-6"}`}>
            {grouped.map((col) => (
              <div
                key={col.key}
                data-testid={`kanban-col-${col.key}`}
                className="bg-white border border-line rounded-sm min-h-[400px] flex flex-col"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => onDrop(col.key, e)}
              >
                <div className="px-4 py-3 border-b border-line flex items-center justify-between" style={{ background: col.tint }}>
                  <div className="text-[11px] uppercase tracking-[0.15em] font-semibold" style={{ color: col.text }}>{col.label}</div>
                  <div className="text-xs text-ink-500">{col.items.length}</div>
                </div>
                <div className="p-2 space-y-2 flex-1">
                  {col.items.map((s) => (
                    <div
                      key={s.id}
                      draggable
                      onDragStart={(e) => { setDragId(s.id); e.dataTransfer.setData("text/plain", s.id); }}
                      onClick={() => nav(`/students/${s.id}`)}
                      data-testid={`kanban-card-${s.id}`}
                      className="bg-white border border-line p-3 rounded-sm cursor-move hover:border-brand transition-colors"
                    >
                      <div className="text-sm font-medium text-ink-900 truncate">{s.full_name}</div>
                      <div className="text-xs text-ink-500 truncate">{s.country_interest || "—"} · {s.course_interest || ""}</div>
                      {s.budget_usd && <div className="text-xs text-ink-700 mt-1">${s.budget_usd.toLocaleString()}/yr</div>}
                    </div>
                  ))}
                  {col.items.length === 0 && <div className="text-xs text-ink-500 px-3 py-6 text-center">Empty</div>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </Layout>
  );
}
