import { useEffect, useState } from "react";
import api from "../lib/api";
import Layout from "../components/Layout";
import { FileText, CheckCircle2 } from "lucide-react";

const CAT_LABEL = { checklist: "Checklist", audit: "Audit", training: "Training", workflow: "Workflow", playbook: "Playbook" };

export default function SOPs() {
  const [list, setList] = useState([]);
  const [selected, setSelected] = useState(null);

  useEffect(() => { api.get("/sops").then((r) => { setList(r.data); setSelected(r.data[0] || null); }); }, []);

  return (
    <Layout>
      <div className="px-4 sm:px-10 py-10 max-w-7xl">
        <div className="label-eyebrow mb-3">Operations</div>
        <h1 className="font-serif text-5xl font-bold tracking-tight">SOP Library</h1>
        <p className="text-ink-700 mt-2 mb-8">Checklists, audits, scripts, and playbooks used across the agency.</p>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="space-y-2" data-testid="sop-list">
            {list.map((s) => (
              <button key={s.id} onClick={() => setSelected(s)} data-testid={`sop-${s.id}`}
                className={`w-full text-left p-4 border rounded-md transition-colors ${selected?.id === s.id ? "border-brand bg-brand/5" : "border-line bg-white hover:border-brand-ai"}`}>
                <div className="text-[10px] uppercase tracking-[0.15em] text-brand-ai font-semibold mb-1">{CAT_LABEL[s.category] || s.category}</div>
                <div className="font-medium text-sm">{s.title}</div>
                <div className="text-xs text-ink-500 mt-1 capitalize">stage: {s.stage}</div>
              </button>
            ))}
          </div>
          <div className="lg:col-span-2 bg-white border border-line rounded-md p-7" data-testid="sop-detail">
            {selected ? (
              <>
                <div className="label-eyebrow mb-2">{CAT_LABEL[selected.category]}</div>
                <h2 className="font-serif text-3xl mb-3">{selected.title}</h2>
                <p className="text-ink-700 mb-6">{selected.summary}</p>
                <h3 className="text-[11px] uppercase tracking-[0.15em] text-ink-500 mb-3">Checklist</h3>
                <ul className="space-y-2">
                  {selected.checklist.map((item, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm">
                      <CheckCircle2 className="w-4 h-4 text-brand mt-0.5 flex-shrink-0" strokeWidth={1.5} />
                      {item}
                    </li>
                  ))}
                </ul>
              </>
            ) : <div className="text-ink-500">Select an SOP from the list.</div>}
          </div>
        </div>
      </div>
    </Layout>
  );
}
