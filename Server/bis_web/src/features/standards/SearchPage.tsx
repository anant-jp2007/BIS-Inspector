"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import type { Recommendation } from "@/lib/types";
import { looksLikeIs, normalizeIs } from "@/lib/is";
import { TYPE_ORDER, typeMeta } from "@/lib/stdtypes";
import { StandardCard } from "@/components/standards/StandardCard";
import { useTitle } from "@/lib/useTitle";
import { Empty, ErrorBox, Notice, PageHeader, ProgressSteps, SkeletonCards, Spinner } from "@/components/ui/ui";

const EXAMPLES = ["IS 18082", "Haridra for traditional medicine", "IS 1356 (Part_1):1972", "methods of test for cement", "concrete masonry blocks"];

function SearchInner() {
  useTitle("Search standards");
  const params = useSearchParams();
  const router = useRouter();
  const initial = params.get("q") || "";
  const [query, setQuery] = useState(initial);
  const [results, setResults] = useState<Recommendation[] | null>(null);
  const [meta, setMeta] = useState<{ exact: string[]; not_found: string[]; normalized: string[]; warning?: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [indexedOnly, setIndexedOnly] = useState(false);

  useEffect(() => {
    const q = params.get("q");
    if (!q) return;
    setQuery(q);
    setLoading(true); setError(""); setTypeFilter("all");
    api.search(q, { limit: 12 })
      .then((r) => { setResults(r.standards); setMeta(r); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [params]);

  const run = (q: string) => { if (q.trim()) router.push(`/search?q=${encodeURIComponent(q.trim())}`); };

  const filtered = useMemo(() => (results || []).filter((r) => (typeFilter === "all" || r.type === typeFilter) && (!indexedOnly || r.indexed)), [results, typeFilter, indexedOnly]);
  const typeCounts = useMemo(() => {
    const c: Record<string, number> = {};
    (results || []).forEach((r) => { c[r.type] = (c[r.type] || 0) + 1; });
    return c;
  }, [results]);

  const preview = looksLikeIs(query) ? normalizeIs(query.match(/IS[^,;]*/i)?.[0] || query) : "";

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader eyebrow="Search" title="Search Indian Standards"
        desc="Search by IS number (any spelling) or by describing the product. Results combine exact lookup, semantic + keyword retrieval over indexed documents, and the full BIS catalogue." />
      <form onSubmit={(e) => { e.preventDefault(); run(query); }} className="flex gap-2">
        <input value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search query"
          placeholder="e.g. IS 18082, or “fly ash bricks for building work”" className="field py-3 text-[15px]" />
        <button className="rounded-xl bg-[var(--blue)] px-5 text-sm font-medium text-white" disabled={loading}>{loading ? <Spinner /> : "Search"}</button>
      </form>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-black/50">
        {preview && preview !== query.trim() ? <span>Interpreted as <span className="mono font-semibold text-black/70">{preview}</span> ·</span> : null}
        <span>Try:</span>
        {EXAMPLES.map((x) => <button key={x} onClick={() => run(x)} className="rounded-full border border-[var(--line)] bg-white px-2.5 py-0.5 hover:border-black/30">{x}</button>)}
      </div>

      <div className="mt-7">
        {error && <ErrorBox message={error} onRetry={() => run(query)} />}
        {loading && <div className="grid gap-4 md:grid-cols-[260px_1fr]"><div className="card h-fit rounded-xl p-4"><ProgressSteps steps={["Normalising IS numbers", "Checking catalogue", "Searching indexed documents", "Following standard references", "Ranking results"]} interval={900} /></div><SkeletonCards n={3} /></div>}
        {!loading && !error && results === null && <Empty title="Search the BIS corpus" desc="Detailed section-level evidence is available for indexed departments (currently AYD and CED); every other catalogue standard is still searchable by number and title." />}
        {!loading && results && (
          <>
            {meta?.not_found?.length ? <div className="mb-4"><Notice tone="warn">{meta.not_found.join(", ")} was not found in the BIS catalogue loaded in this system.</Notice></div> : null}
            {meta?.warning ? <div className="mb-4"><Notice tone="warn">{meta.warning}</Notice></div> : null}
            {results.length > 0 && (
              <div className="mb-4 flex flex-wrap items-center gap-1.5">
                <button onClick={() => setTypeFilter("all")} className={`rounded-full px-3 py-1 text-[12px] ${typeFilter === "all" ? "bg-[var(--foreground)] text-white" : "bg-black/[.05] text-black/65"}`}>All · {results.length}</button>
                {TYPE_ORDER.filter((t) => typeCounts[t]).map((t) => {
                  const m = typeMeta(t);
                  return <button key={t} onClick={() => setTypeFilter(t)} className="rounded-full px-3 py-1 text-[12px]" style={typeFilter === t ? { background: m.color, color: "#fff" } : { background: m.bg, color: m.color }}>{m.label} · {typeCounts[t]}</button>;
                })}
                <label className="ml-auto flex items-center gap-1.5 text-xs text-black/60"><input type="checkbox" checked={indexedOnly} onChange={(e) => setIndexedOnly(e.target.checked)} /> Full text indexed only</label>
              </div>
            )}
            {filtered.length === 0 ? <Empty title="No matching standards" desc="Try another spelling of the IS number or a broader product description." /> :
              <div className="space-y-2.5">{filtered.map((r) => <StandardCard key={r.is_number} rec={r} />)}</div>}
          </>
        )}
      </div>
    </div>
  );
}

export default function SearchPage() {
  return <Suspense fallback={null}><SearchInner /></Suspense>;
}
