"use client";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { getStandard, getReferrals, getNeighbors } from "@/lib/api";
import Graph from "@/components/Graph";

const TABS = [
  { id: "sections", label: "Sections" },
  { id: "tables", label: "Tables" },
  { id: "graph", label: "Graph" },
  { id: "refs", label: "Referrals" },
] as const;

export default function StandardPage() {
  const params = useParams();
  const is = decodeURIComponent(String(params.is));

  const [std, setStd] = useState<any>(null);
  const [refs, setRefs] = useState<any>(null);
  const [graph, setGraph] = useState<{ nodes: any[]; edges: any[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("sections");

  useEffect(() => {
    Promise.all([getStandard(is), getReferrals(is), getNeighbors(is)])
      .then(([s, r, g]) => { setStd(s); setRefs(r); setGraph(g); })
      .catch((e) => setErr(e.message));
  }, [is]);

  if (err) {
    return (
      <p className="border-l-2 border-[#A6291F] pl-3 text-sm text-[#A6291F]">{err}</p>
    );
  }
  if (!std) return <p className="text-sm text-[#171A1C]/45">Loading…</p>;

  const s = std.standard;

  return (
    <div>
      <header className="mb-6 border-b border-[#171A1C]/15 pb-6">
        <div className="font-mono text-sm text-[#2B4C6F]">{s.is_number}</div>
        <h1 className="mt-1 font-serif text-2xl tracking-tight">{s.title || "(no title)"}</h1>
        <div className="mt-2 text-sm text-[#171A1C]/50">
          {s.dept_alias} · {s.committee_code} · {s.group_name || "—"}
        </div>
      </header>

      <div className="flex gap-6 border-b border-[#171A1C]/15 text-sm">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`border-b py-2.5 ${
              tab === t.id
                ? "border-[#2B4C6F] font-medium text-[#171A1C]"
                : "border-transparent text-[#171A1C]/50 hover:text-[#171A1C]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-6">
        {tab === "sections" && (
          <div className="space-y-2">
            {std.sections.length === 0 && (
              <p className="text-sm text-[#171A1C]/45">No sections.</p>
            )}
            {std.sections.map((sec: any) => (
              <details
                key={sec.uid}
                className="border border-[#171A1C]/15 bg-white px-4 py-3"
                style={{ marginLeft: (sec.level || 1) * 8 }}
              >
                <summary className="cursor-pointer text-sm font-medium">
                  {sec.hn} {sec.ht}
                </summary>
                <p className="mt-2 whitespace-pre-wrap text-sm text-[#171A1C]/70">
                  {sec.text}
                </p>
              </details>
            ))}
          </div>
        )}

        {tab === "tables" && (
          <div className="space-y-2">
            {std.tables.length === 0 && (
              <p className="text-sm text-[#171A1C]/45">No tables.</p>
            )}
            {std.tables.map((t: any) => (
              <div key={t.table_id} className="border border-[#171A1C]/15 bg-white px-4 py-3 text-sm">
                <div className="font-mono">{t.table_id}</div>
                <div className="mt-0.5 text-[#171A1C]/50">page {t.page} · {t.rows} rows</div>
                <div className="mt-0.5 text-xs text-[#171A1C]/35">{t.file}</div>
              </div>
            ))}
          </div>
        )}

        {tab === "graph" && graph && <Graph nodes={graph.nodes} edges={graph.edges} />}

        {tab === "refs" && refs && (
          <div className="grid grid-cols-2 gap-8">
            <div>
              <h3 className="mb-2 text-sm font-medium">
                Referred to ({refs.referred_to.length})
              </h3>
              <ul className="space-y-1.5 text-sm">
                {refs.referred_to.map((r: any) => (
                  <li key={r.is_number}>
                    <a
                      href={`/standards/${encodeURIComponent(r.is_number)}`}
                      className="font-mono text-[#2B4C6F] underline decoration-[#2B4C6F]/30 underline-offset-2"
                    >
                      {r.is_number}
                    </a>
                    <span className="text-[#171A1C]/50"> — {r.title}</span>
                  </li>
                ))}
                {refs.referred_to.length === 0 && (
                  <li className="text-[#171A1C]/45">None.</li>
                )}
              </ul>
            </div>
            <div>
              <h3 className="mb-2 text-sm font-medium">
                Referred by ({refs.referred_by.length})
              </h3>
              <ul className="space-y-1.5 text-sm">
                {refs.referred_by.map((r: any) => (
                  <li key={r.is_number}>
                    <a
                      href={`/standards/${encodeURIComponent(r.is_number)}`}
                      className="font-mono text-[#2B4C6F] underline decoration-[#2B4C6F]/30 underline-offset-2"
                    >
                      {r.is_number}
                    </a>
                    <span className="text-[#171A1C]/50"> — {r.title}</span>
                  </li>
                ))}
                {refs.referred_by.length === 0 && (
                  <li className="text-[#171A1C]/45">None.</li>
                )}
              </ul>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}