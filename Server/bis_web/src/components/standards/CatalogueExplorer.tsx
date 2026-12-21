"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { standardHref } from "@/lib/is";
import { TYPE_ORDER, typeMeta } from "@/lib/stdtypes";
import { useBasket } from "@/components/layout/providers";
import { Icon } from "@/components/ui/Icon";
import { ErrorBox, IndexBadge, Skeleton, TypeBadge } from "@/components/ui/ui";
import CatalogueTree from "@/components/standards/CatalogueTree";

type Dept = { alias: string; name: string; committees: number; standards: number };
type Cttee = { code: string; title: string; standards: number; indexed: number };
type Std = { is_number: string; title: string; type: string; type_label: string; indexed: boolean; year?: number };

function Column({ title, icon, count, children, loading }: { title: string; icon: string; count?: number; children: React.ReactNode; loading?: boolean }) {
  return (
    <section className="flex min-h-0 w-[270px] shrink-0 flex-col rounded-2xl border border-[var(--line)] bg-white max-md:w-[82vw]">
      <header className="flex items-center gap-2 border-b border-[var(--line)] px-3.5 py-2.5">
        <Icon name={icon} size={15} className="text-[var(--blue)]" />
        <span className="text-[12px] font-semibold uppercase tracking-[.1em] text-black/60">{title}</span>
        {count !== undefined && <span className="ml-auto rounded-full bg-black/[.05] px-2 text-[11px] text-black/55">{count}</span>}
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto p-1.5">{loading ? <div className="space-y-2 p-2">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-9" />)}</div> : children}</div>
    </section>
  );
}

function Row({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} aria-pressed={active}
      className={`flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left transition ${active ? "bg-[#e8eef5] ring-1 ring-[var(--blue)]/30" : "hover:bg-black/[.03]"}`}>
      {children}
      <Icon name="chevron-right" size={14} className={`mt-0.5 ml-auto ${active ? "text-[var(--blue)]" : "text-black/25"}`} />
    </button>
  );
}

export default function CatalogueExplorer() {
  const basket = useBasket();
  const [depts, setDepts] = useState<Dept[] | null>(null);
  const [dept, setDept] = useState<Dept | null>(null);
  const [cttees, setCttees] = useState<Cttee[] | null>(null);
  const [cttee, setCttee] = useState<Cttee | null>(null);
  const [stds, setStds] = useState<Std[] | null>(null);
  const [std, setStd] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [q, setQ] = useState("");
  const [typeFilter, setTypeFilter] = useState("all");
  const [loading, setLoading] = useState<string>("");
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"columns" | "tree">("columns");
  const rowRef = useRef<HTMLDivElement>(null);
  useEffect(() => { const el = rowRef.current; if (el) el.scrollTo({ left: el.scrollWidth, behavior: "smooth" }); }, [dept, cttee, std, detail]);

  useEffect(() => { api.departments().then((d) => setDepts(d.filter((x: Dept) => x.standards).sort((a: Dept, b: Dept) => a.alias.localeCompare(b.alias)))).catch((e) => setError(e.message)); }, []);

  const pickDept = (d: Dept) => {
    setDept(d); setCttee(null); setStds(null); setStd(null); setDetail(null); setCttees(null); setLoading("c");
    api.departmentCommittees(d.alias).then((r) => setCttees(r.committees.filter((c: Cttee) => c.standards))).catch((e) => setError(e.message)).finally(() => setLoading(""));
  };
  const pickCttee = (c: Cttee) => {
    setCttee(c); setStd(null); setDetail(null); setStds(null); setQ(""); setTypeFilter("all"); setLoading("s");
    api.committeeStandards(c.code).then((r) => setStds(r.standards)).catch((e) => setError(e.message)).finally(() => setLoading(""));
  };
  const pickStd = (id: string) => {
    // Detail is fetched only when the user opens a standard.
    setStd(id); setDetail(null); setLoading("d");
    api.standard(id).then(setDetail).catch((e) => setError(e.message)).finally(() => setLoading(""));
  };

  const shown = useMemo(() => (stds || []).filter((x) => (typeFilter === "all" || x.type === typeFilter) &&
    (!q || `${x.is_number} ${x.title}`.toLowerCase().includes(q.toLowerCase()))), [stds, q, typeFilter]);
  const typesHere = useMemo(() => TYPE_ORDER.filter((t) => (stds || []).some((x) => x.type === t)), [stds]);
  const relGroups = useMemo(() => {
    const out: Record<string, any[]> = {};
    (detail?.related || []).forEach((r: any) => { (out[r.type] ||= []).push(r); });
    return TYPE_ORDER.filter((t) => out[t]).map((t) => ({ type: t, items: out[t] }));
  }, [detail]);
  const maxStd = Math.max(...(depts || []).map((d) => d.standards), 1);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-[var(--line)] bg-white p-1" role="tablist" aria-label="Explorer view">
          {([["columns", "Columns", "layers"], ["tree", "Tree graph", "network"]] as const).map(([k, label, icon]) => (
            <button key={k} role="tab" aria-selected={mode === k} onClick={() => setMode(k)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] ${mode === k ? "bg-[var(--blue)] text-white" : "text-black/60 hover:text-black"}`}>
              <Icon name={icon} size={14} />{label}
            </button>
          ))}
        </div>
        {mode === "tree" && cttee && (
          <div className="flex flex-wrap items-center gap-1.5">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter standards…" className="field w-[200px] py-1.5 text-[12.5px]" aria-label="Filter standards" />
            {typesHere.length > 1 && [["all", "All"] as const, ...typesHere.map((t) => [t, typeMeta(t).label] as const)].map(([t, label]) => {
              const m = t === "all" ? null : typeMeta(t);
              const on = typeFilter === t;
              return <button key={t} onClick={() => setTypeFilter(t)} aria-pressed={on} className="rounded-full px-2.5 py-1 text-[11px]"
                style={m ? (on ? { background: m.color, color: "#fff" } : { background: m.bg, color: m.color }) : (on ? { background: "#171a1c", color: "#fff" } : { background: "rgba(0,0,0,.05)" })}>{label}</button>;
            })}
          </div>
        )}
      </div>
      <nav className="mb-3 flex flex-wrap items-center gap-1.5 text-[13px]" aria-label="Catalogue path">
        <span className="flex items-center gap-1.5 text-black/55"><Icon name="landmark" size={14} />Departments</span>
        {dept && <><Icon name="chevron-right" size={13} className="text-black/30" /><span className="flex items-center gap-1.5 font-medium">{dept.alias}<span className="font-normal text-black/50">· {dept.name}</span></span></>}
        {cttee && <><Icon name="chevron-right" size={13} className="text-black/30" /><span className="flex items-center gap-1.5"><Icon name="users" size={14} className="text-black/45" />{cttee.code}</span></>}
        {std && <><Icon name="chevron-right" size={13} className="text-black/30" /><span className="mono font-semibold text-[var(--blue)]">{std}</span></>}
      </nav>
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      {mode === "tree" && depts && (
        <CatalogueTree depts={depts} dept={dept} cttees={cttees} cttee={cttee} stds={cttee ? shown : null} std={std} detail={detail}
          onDept={pickDept} onCttee={pickCttee} onStd={pickStd} loading={loading} />
      )}
      {mode === "columns" && <div ref={rowRef} className="flex h-[620px] gap-3 overflow-x-auto pb-2">
        <Column title="Departments" icon="landmark" count={depts?.length} loading={!depts}>
          {(depts || []).map((d) => (
            <Row key={d.alias} active={dept?.alias === d.alias} onClick={() => pickDept(d)}>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2"><span className="mono text-[13px] font-semibold">{d.alias}</span><span className="text-[11px] text-black/45">{d.committees} cttees · {d.standards.toLocaleString()} std</span></span>
                <span className="block truncate text-[12px] text-black/60">{d.name}</span>
                <span className="mt-1 block h-1 rounded-full bg-black/[.05]"><span className="block h-full rounded-full bg-[#9fb3c8]" style={{ width: `${(d.standards / maxStd) * 100}%` }} /></span>
              </span>
            </Row>
          ))}
        </Column>

        {dept && (
          <Column title="Committees" icon="users" count={cttees?.length} loading={loading === "c"}>
            {(cttees || []).map((c) => (
              <Row key={c.code} active={cttee?.code === c.code} onClick={() => pickCttee(c)}>
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline gap-2"><span className="mono text-[13px] font-semibold">{c.code}</span><span className="text-[11px] text-black/45">{c.standards} std{c.indexed ? ` · ${c.indexed} indexed` : ""}</span></span>
                  <span className="block text-[12px] leading-4 text-black/60">{c.title}</span>
                </span>
              </Row>
            ))}
          </Column>
        )}

        {cttee && (
          <Column title="Standards" icon="file-text" count={stds ? shown.length : undefined} loading={loading === "s"}>
            <div className="sticky top-0 z-10 space-y-1.5 bg-white p-1.5">
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by number or title…" className="field py-1.5 text-[12.5px]" aria-label="Filter standards" />
              {typesHere.length > 1 && (
                <div className="flex flex-wrap gap-1">
                  <button onClick={() => setTypeFilter("all")} aria-pressed={typeFilter === "all"} className={`rounded-full px-2 py-0.5 text-[10.5px] ${typeFilter === "all" ? "bg-[var(--foreground)] text-white" : "bg-black/[.05] text-black/60"}`}>All</button>
                  {typesHere.map((t) => { const m = typeMeta(t); return <button key={t} onClick={() => setTypeFilter(t)} aria-pressed={typeFilter === t} className="rounded-full px-2 py-0.5 text-[10.5px]" style={typeFilter === t ? { background: m.color, color: "#fff" } : { background: m.bg, color: m.color }}>{m.label}</button>; })}
                </div>
              )}
            </div>
            {shown.map((x) => (
              <Row key={x.is_number} active={std === x.is_number} onClick={() => pickStd(x.is_number)}>
                <span className="mt-1 h-2 w-2 shrink-0 rounded-full" style={{ background: typeMeta(x.type).color }} title={x.type_label} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5"><span className="mono text-[12.5px] font-semibold">{x.is_number}</span>{x.indexed && <Icon name="file-check-2" size={12} className="text-[#1f6b4a]" title="Full text indexed" />}</span>
                  <span className="line-clamp-2 block text-[12px] leading-4 text-black/60">{x.title || "—"}</span>
                </span>
              </Row>
            ))}
            {stds && shown.length === 0 && <div className="p-3 text-[12px] text-black/50">No standards match.</div>}
          </Column>
        )}

        {std && (
          <section className="flex min-h-0 w-[400px] shrink-0 flex-col rounded-2xl border border-[var(--line)] bg-white max-md:w-[88vw]">
            {!detail ? <div className="space-y-2 p-4"><Skeleton className="h-6 w-40" /><Skeleton className="h-4 w-3/4" /><Skeleton className="h-40" /></div> : (() => {
              const s = detail.standard;
              const secs = (detail.sections || []).filter((x: any) => x.hn || x.ht);
              return (
                <div className="min-h-0 flex-1 overflow-y-auto p-4">
                  <div className="mono text-[16px] font-semibold" style={{ color: typeMeta(s.type).color }}>{s.is_number}</div>
                  <div className="mt-1 text-[13.5px] leading-5">{s.title}</div>
                  <div className="mt-2 flex flex-wrap gap-1.5"><TypeBadge type={s.type} label={s.type_label} size="xs" /><IndexBadge indexed={s.indexed} /></div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <button onClick={() => basket.toggle({ is_number: s.is_number, title: s.title, type: s.type, type_label: s.type_label, indexed: s.indexed })}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[12px] font-medium ${basket.has(s.is_number) ? "bg-[var(--blue)] text-white" : "border border-[var(--line)]"}`}>
                      <Icon name={basket.has(s.is_number) ? "circle-check" : "plus"} size={13} />{basket.has(s.is_number) ? "In basket" : "Add to tender"}</button>
                    <Link href={`/graph?id=${encodeURIComponent(s.is_number)}`} className="inline-flex items-center gap-1 rounded-lg border border-[var(--line)] px-2.5 py-1.5 text-[12px] no-underline"><Icon name="network" size={13} />Graph</Link>
                    <Link href={standardHref(s.is_number)} className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[12px] text-[var(--blue)] no-underline">Open <Icon name="arrow-right" size={13} /></Link>
                  </div>

                  <div className="mt-4">
                    <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[.1em] text-black/50"><Icon name="list-tree" size={13} />Sections {secs.length ? `· ${secs.length}` : ""}</div>
                    {!s.indexed ? <p className="text-[12px] text-black/50">Detailed indexed document unavailable — catalogue entry only.</p>
                      : secs.length === 0 ? <p className="text-[12px] text-black/50">No section text extracted ({detail.tables.length} tables indexed).</p>
                      : <ol className="max-h-[180px] space-y-0.5 overflow-y-auto pr-1">
                          {secs.slice(0, 60).map((x: any) => (
                            <li key={x.uid} className="flex gap-2 text-[12px]" style={{ paddingLeft: Math.max(0, (x.level || 1) - 1) * 10 }}>
                              <span className="mono w-9 shrink-0 text-black/45">{x.hn}</span><span className="flex-1 truncate">{x.ht}</span>
                              {x.pages?.length ? <span className="shrink-0 text-[10.5px] text-black/40">p.{x.pages[0]}</span> : null}
                            </li>))}
                        </ol>}
                  </div>

                  <div className="mt-4">
                    <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[.1em] text-black/50"><Icon name="link-2" size={13} />Related standards · {detail.related.length}</div>
                    {relGroups.length === 0 ? <p className="text-[12px] text-black/50">No related standards recorded.</p> : (
                      <div className="space-y-2.5">
                        {relGroups.map((g) => (
                          <div key={g.type}>
                            <TypeBadge type={g.type} size="xs" label={`${typeMeta(g.type).label} · ${g.items.length}`} />
                            <div className="mt-1.5 flex flex-wrap gap-1">
                              {g.items.slice(0, 14).map((r: any) => (
                                <button key={r.is_number} onClick={() => pickStd(r.is_number)} title={`${r.relation === "Normative reference" ? "Cites" : "Cited by"} · ${r.title}`}
                                  className="mono inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] hover:bg-black/[.03]"
                                  style={{ borderColor: typeMeta(g.type).color + "55", color: typeMeta(g.type).color }}>
                                  <Icon name={r.relation === "Normative reference" ? "arrow-right" : "history"} size={10} strokeWidth={2.2} />{r.is_number}
                                </button>))}
                              {g.items.length > 14 && <span className="text-[11px] text-black/40">+{g.items.length - 14}</span>}
                            </div>
                          </div>
                        ))}
                        <p className="text-[10.5px] text-black/45"><Icon name="arrow-right" size={10} className="inline" /> cites · <Icon name="history" size={10} className="inline" /> cited by — click to drill in</p>
                      </div>
                    )}
                  </div>
                </div>
              );
            })()}
          </section>
        )}
        {!dept && depts && (
          <div className="flex w-[320px] shrink-0 flex-col justify-center rounded-2xl border border-dashed border-black/15 p-6 text-[13px] leading-6 text-black/55">
            <Icon name="landmark" size={22} className="mb-2 text-[var(--blue)]" />
            Pick a department to see its technical committees, then a committee to list its standards. Opening a standard shows its sections and colour-coded related standards.
          </div>
        )}
      </div>}
    </div>
  );
}
