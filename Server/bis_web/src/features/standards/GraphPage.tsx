"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { normalizeIs } from "@/lib/is";
import StandardGraph from "@/components/standards/StandardGraph";
import CatalogueExplorer from "@/components/standards/CatalogueExplorer";
import { useTitle } from "@/lib/useTitle";
import { ErrorBox, PageHeader, Skeleton, Spinner } from "@/components/ui/ui";

const PRESETS = ["IS 456:2000", "IS 269:2015", "IS 18082:2022", "IS 2185 (Part 1):2005"];

function Coverage() {
  const [deps, setDeps] = useState<any[] | null>(null);
  const [meta, setMeta] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([api.departments(), api.metadata()]).then(([d, m]) => { setDeps(d); setMeta(m); }).catch((e) => setError(e.message));
  }, []);
  if (error) return <ErrorBox message={error} />;
  if (!deps) return <Skeleton className="h-64" />;
  const max = Math.max(...deps.map((d) => d.standards || 0), 1);
  const indexed = meta?.indexed_by_dept || {};
  return (
    <div className="card rounded-2xl p-5">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="label">Catalogue coverage</div>
          <div className="mt-1 text-sm text-black/60">Department → committees → standards. Dark bar = standards with indexed full text.</div>
        </div>
        <div className="text-xs text-black/50">{meta?.standards?.toLocaleString()} standards · {meta?.committees} committees · {meta?.indexed_standards} indexed</div>
      </div>
      <div className="mt-4 space-y-1.5">
        {deps.filter((d) => d.standards).sort((a, b) => b.standards - a.standards).map((d) => (
          <div key={d.alias} className="grid grid-cols-[64px_1fr_110px] items-center gap-3 text-[12px]">
            <span className="mono font-semibold" title={d.name}>{d.alias}</span>
            <div className="relative h-4 rounded bg-black/[.05]" title={`${d.name}: ${d.standards} standards, ${indexed[d.alias] || 0} indexed`}>
              <div className="absolute inset-y-0 left-0 rounded bg-[#b9c7d6]" style={{ width: `${(d.standards / max) * 100}%` }} />
              <div className="absolute inset-y-0 left-0 rounded bg-[var(--blue)]" style={{ width: `${((indexed[d.alias] || 0) / max) * 100}%` }} />
            </div>
            <span className="text-right text-black/55">{d.standards} std · {d.committees} cttee</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function GraphInner() {
  const params = useSearchParams();
  useTitle(params.get("id") ? `Graph · ${params.get("id")}` : "Standards graph");
  const router = useRouter();
  const id = params.get("id");
  const [input, setInput] = useState(id || "");
  const [resolving, setResolving] = useState(false);
  const [error, setError] = useState("");
  const [focus, setFocus] = useState<string | null>(null);

  useEffect(() => {
    if (!id) { setFocus(null); return; }
    setInput(id); setError(""); setResolving(true);
    api.resolve(id).then((r) => {
      if (r.found) setFocus(r.is_number);
      else { setFocus(null); setError(`${r.normalized} is not in the BIS catalogue loaded in this system.`); }
    }).catch((e) => setError(e.message)).finally(() => setResolving(false));
  }, [id]);

  const go = (v: string) => { if (v.trim()) router.push(`/graph?id=${encodeURIComponent(normalizeIs(v.trim()))}`); };

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="Standards graph" title="Standards relationship graph"
        desc="Browse the catalogue from department to committee to standard, or enter an IS number to see its relationship graph: what it cites, what cites it, and its committee and classification." />
      <form onSubmit={(e) => { e.preventDefault(); go(input); }} className="mb-3 flex flex-wrap gap-2">
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Enter an IS number, e.g. IS 456:2000" className="field max-w-md" aria-label="IS number" />
        <button className="min-h-11 rounded-xl bg-[var(--blue)] px-5 text-sm font-medium text-white max-sm:w-full">{resolving ? <Spinner /> : "Show graph"}</button>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-black/50">
          {PRESETS.map((p) => <button type="button" key={p} onClick={() => go(p)} className="mono rounded-full border border-[var(--line)] bg-white px-2.5 py-0.5 hover:border-black/30">{p}</button>)}
        </div>
      </form>
      {error && <div className="mb-4"><ErrorBox message={error} /></div>}
      {focus ? <StandardGraph key={focus} focus={focus} height={600} /> : !resolving && (
        <div className="space-y-6">
          <CatalogueExplorer />
          <Coverage />
        </div>
      )}
    </div>
  );
}

export default function GraphPage() {
  return <Suspense fallback={null}><GraphInner /></Suspense>;
}
