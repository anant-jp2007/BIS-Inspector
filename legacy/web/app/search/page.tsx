"use client";
import { useState } from "react";
import Link from "next/link";
import { search, Hit } from "@/lib/api";

export default function SearchPage() {
  const [q, setQ] = useState("");
  const [dept, setDept] = useState("");
  const [kind, setKind] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function go() {
    if (!q.trim()) return;
    setLoading(true);
    setErr(null);
    try {
      const r = await search(q, { dept: dept || undefined, kind: kind || undefined, limit: 15 });
      setHits(r.hits);
    } catch (e: any) {
      setErr(e.message);
    }
    setSearched(true);
    setLoading(false);
  }

  return (
    <div className="max-w-2xl">
      <header className="mb-8 border-b border-[#171A1C]/15 pb-6">
        <h1 className="font-serif text-3xl tracking-tight">Search standards</h1>
        <p className="mt-2 text-sm text-[#171A1C]/65">
          Hybrid dense + keyword search across sections and tables.
        </p>
      </header>

      <div className="flex flex-wrap gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && go()}
          placeholder="e.g. retention time of pesticides"
          className="min-w-0 flex-1 border border-[#171A1C]/25 bg-white px-3 py-2 text-sm focus:border-[#2B4C6F] focus:outline-none"
        />
        <select
          value={dept}
          onChange={(e) => setDept(e.target.value)}
          className="border border-[#171A1C]/25 bg-white px-2 py-2 text-sm"
        >
          <option value="">All depts</option>
          <option value="AYD">AYD</option>
          <option value="CED">CED</option>
        </select>
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value)}
          className="border border-[#171A1C]/25 bg-white px-2 py-2 text-sm"
        >
          <option value="">All kinds</option>
          <option value="section">Sections</option>
          <option value="table">Tables</option>
        </select>
        <button
          onClick={go}
          disabled={loading || !q.trim()}
          className="bg-[#2B4C6F] px-5 py-2 text-sm text-white disabled:opacity-40"
        >
          {loading ? "Searching…" : "Search"}
        </button>
      </div>

      {err && (
        <p className="mt-4 border-l-2 border-[#A6291F] pl-3 text-sm text-[#A6291F]">{err}</p>
      )}

      {searched && !err && hits.length === 0 && !loading && (
        <p className="mt-8 text-sm text-[#171A1C]/45">No results for that query.</p>
      )}

      <div className="mt-8 divide-y divide-[#171A1C]/10 border-t border-[#171A1C]/15">
        {hits.map((h, i) => (
          <Link
            key={i}
            href={`/standards/${encodeURIComponent(h.standard_id)}`}
            className="block py-4 hover:bg-[#171A1C]/[0.02]"
          >
            <div className="flex items-center justify-between text-xs">
              <span className="font-mono text-[#2B4C6F]">{h.standard_id}</span>
              <span className="font-mono text-[#171A1C]/40">score {h.score}</span>
            </div>
            <div className="mt-1 text-sm font-medium">
              {h.heading_number} {h.heading_title}
            </div>
            <p className="mt-1 line-clamp-2 text-sm text-[#171A1C]/60">{h.snippet}</p>
            <div className="mt-1.5 text-xs text-[#171A1C]/40">
              {h.kind} · {h.dept}
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}