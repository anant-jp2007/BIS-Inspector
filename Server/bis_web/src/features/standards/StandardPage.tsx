"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { normalizeIs, standardHref } from "@/lib/is";
import { TYPE_ORDER, typeMeta } from "@/lib/stdtypes";
import { useBasket } from "@/components/layout/providers";
import StandardGraph from "@/components/standards/StandardGraph";
import ComparePanel from "@/components/standards/ComparePanel";
import { Icon } from "@/components/ui/Icon";
import { useTitle } from "@/lib/useTitle";
import { Empty, ErrorBox, IndexBadge, Notice, Skeleton, TypeBadge } from "@/components/ui/ui";

const TABS = [["overview", "Overview"], ["sections", "Sections"], ["allied", "Allied standards"], ["compare", "Compare"], ["graph", "Graph"], ["compliance", "Compliance & revision"]] as const;

function Meta({ k, v }: { k: string; v?: React.ReactNode }) {
  if (v === undefined || v === null || v === "") return null;
  return <div className="grid grid-cols-[140px_1fr] gap-3 border-b border-[var(--line)] py-2 text-[13px] last:border-0"><dt className="text-black/50">{k}</dt><dd>{v}</dd></div>;
}

function StandardInner() {
  const params = useSearchParams();
  const id = normalizeIs(params.get("id") || "");
  useTitle(id || "Standard");
  const basket = useBasket();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState<number>(0);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("overview");
  const [openSec, setOpenSec] = useState<string | null>(null);
  const [secQuery, setSecQuery] = useState("");

  useEffect(() => {
    if (!id) return;
    setData(null); setError(""); setTab("overview");
    api.standard(id).then(setData).catch((e) => { setError(e.message); setStatus(e.status); });
  }, [id]);

  const s = data?.standard;
  const related: any[] = useMemo(() => data?.related || [], [data]);
  const groupedRel = useMemo(() => {
    const g: Record<string, any[]> = {};
    related.forEach((r) => { (g[r.relation] ||= []).push(r); });
    return g;
  }, [related]);
  const sections: any[] = useMemo(() => (data?.sections || []).filter((x: any) => x.hn || x.ht)
    .filter((x: any) => !secQuery || `${x.hn} ${x.ht} ${x.text}`.toLowerCase().includes(secQuery.toLowerCase())), [data, secQuery]);

  if (!id) return <Empty title="No standard selected" desc="Open a standard from search or the assistant." />;
  if (error) return (
    <div className="mx-auto max-w-3xl space-y-4">
      <ErrorBox message={error} />
      {status === 404 && <p className="text-sm text-black/60">Try <Link href={`/search?q=${encodeURIComponent(id)}`} className="text-[var(--blue)]">searching for {id}</Link> — the edition year may differ.</p>}
    </div>
  );
  if (!s) return <div className="mx-auto max-w-6xl space-y-3"><Skeleton className="h-8 w-64" /><Skeleton className="h-5 w-2/3" /><Skeleton className="mt-6 h-64" /></div>;

  const inBasket = basket.has(s.is_number);
  const rev = data.revision || {};
  const comp = data.compliance || {};
  const m = typeMeta(s.type);

  return (
    <div className="mx-auto max-w-6xl">
      <div className="text-xs text-black/45"><Link href="/search" className="no-underline hover:underline">Search</Link> / {s.dept_alias || s.dept || "Catalogue"}{s.committee_code ? ` / ${s.committee_code}` : ""}</div>
      <header className="mt-2 flex flex-wrap items-start justify-between gap-4 border-b border-[var(--line)] pb-5">
        <div className="min-w-0 max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="mono text-[26px] font-semibold tracking-tight" style={{ color: m.color }}>{s.is_number}</h1>
            <TypeBadge type={s.type} label={s.type_label} />
            <IndexBadge indexed={s.indexed} />
            {rev.is_latest === false && <span className="rounded-full bg-[#fcf5e8] px-2 py-0.5 text-[11px] font-medium text-[#8a560b]">Later edition: {rev.latest_edition}</span>}
          </div>
          <p className="display-font mt-2 text-[21px] leading-snug">{s.title || "Title not available in catalogue"}</p>
          {s.requested && normalizeIs(s.requested) !== s.is_number && <p className="mt-1 text-xs text-black/50">You opened {s.requested}; showing the catalogue edition {s.is_number}.</p>}
        </div>
        <div className="flex gap-2">
          <button onClick={() => basket.toggle({ is_number: s.is_number, title: s.title, type: s.type, type_label: s.type_label, indexed: s.indexed, year: s.year, dept: s.dept_alias, committee: s.committee_code })}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${inBasket ? "bg-[var(--blue)] text-white" : "border border-[var(--line)] bg-white hover:border-[var(--blue)]"}`}>{inBasket ? "✓ In tender basket" : "+ Add to tender"}</button>
          <Link href={`/chat?q=${encodeURIComponent(`Explain ${s.is_number} and the related test standards`)}`} className="rounded-lg border border-[var(--line)] bg-white px-4 py-2 text-sm no-underline">Ask assistant</Link>
        </div>
      </header>

      {!s.indexed && <div className="mt-4"><Notice>This standard is listed in the BIS catalogue, but the detailed indexed document is not available yet. Metadata, relationships and compliance are shown; section-level evidence will appear once its department is ingested.</Notice></div>}

      <nav className="no-scrollbar mt-5 flex gap-1 overflow-x-auto border-b border-[var(--line)]" role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm ${tab === k ? "border-[var(--blue)] font-medium text-[var(--blue)]" : "border-transparent text-black/55 hover:text-black"}`}>
            {label}{k === "sections" && s.indexed ? ` · ${data.sections.length}` : ""}{k === "allied" ? ` · ${related.length}` : ""}
          </button>
        ))}
      </nav>

      <div className="mt-6">
        {tab === "overview" && (
          <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
            <dl className="card rounded-2xl px-5 py-2">
              <Meta k="IS number" v={<span className="mono">{s.is_number}</span>} />
              <Meta k="Title" v={s.title} />
              <Meta k="Edition" v={s.year} />
              <Meta k="Status" v={rev.status} />
              <Meta k="Standard type" v={<span className="flex flex-wrap gap-1">{(s.tags || [s.type]).map((t: string) => <TypeBadge key={t} type={t} size="xs" />)}</span>} />
              <Meta k="Department" v={s.dept_name ? `${s.dept_name} (${s.dept_alias})` : s.dept_alias || s.dept} />
              <Meta k="Committee" v={s.committee_code ? `${s.committee_code}${s.committee_title ? " — " + s.committee_title : ""}` : undefined} />
              <Meta k="Classification" v={[s.group_name, s.subgroup_name, s.subsubgroup_name].filter(Boolean).join(" › ") || undefined} />
              <Meta k="Source document" v={s.source_pdf} />
              <Meta k="Indexed content" v={s.indexed ? `${data.sections.length} sections, ${data.tables.length} tables` : "Catalogue only"} />
            </dl>
            <div className="space-y-4">
              <div className="card rounded-2xl p-5">
                <div className="label">Allied standards</div>
                {related.length === 0 ? <p className="mt-2 text-sm text-black/50">No related standards recorded in the graph.</p> : (
                  <div className="mt-3 space-y-2">
                    {TYPE_ORDER.filter((t) => related.some((r) => r.type === t)).map((t) => (
                      <div key={t} className="flex items-center justify-between text-[13px]">
                        <TypeBadge type={t} size="xs" /><span className="text-black/55">{related.filter((r) => r.type === t).length}</span>
                      </div>
                    ))}
                    <button onClick={() => setTab("allied")} className="mt-1 text-[13px] text-[var(--blue)] hover:underline">View all {related.length} →</button>
                  </div>
                )}
              </div>
              <div className="card rounded-2xl p-5">
                <div className="label">Certification</div>
                <p className="mt-2 text-sm text-black/65">{comp.available ? `${(comp.data?.schemes || []).join(", ")}${comp.data?.bis_certification?.mandatory ? " — compulsory" : ""}` : "Not under a BIS compulsory certification scheme."}</p>
                <button onClick={() => setTab("compliance")} className="mt-2 text-[13px] text-[var(--blue)] hover:underline">Compliance & revision →</button>
              </div>
            </div>
          </div>
        )}

        {tab === "sections" && (!s.indexed ? <Empty title="Detailed indexed document unavailable" desc="Section hierarchy and page evidence appear once this department's PDFs are ingested." />
          : data.sections.length === 0 ? <Empty title="No section text extracted for this document" desc={`The indexed copy of this standard contains ${data.tables.length} table${data.tables.length === 1 ? "" : "s"} but no extractable section text (likely a scanned PDF). Table content is still used for search and chat evidence.`} /> : (
          <div>
            <input value={secQuery} onChange={(e) => setSecQuery(e.target.value)} placeholder="Filter sections…" className="field mb-3 max-w-sm" />
            <div className="card divide-y divide-[var(--line)] rounded-2xl">
              {sections.length === 0 && <div className="p-5 text-sm text-black/50">No sections match.</div>}
              {sections.map((x) => (
                <div key={x.uid}>
                  <button onClick={() => setOpenSec(openSec === x.uid ? null : x.uid)} className="flex w-full items-baseline gap-3 px-4 py-2.5 text-left hover:bg-black/[.02]" style={{ paddingLeft: 16 + Math.max(0, (x.level || 1) - 1) * 18 }}>
                    <span className="mono w-12 shrink-0 text-[12px] text-black/50">{x.hn}</span>
                    <span className="flex-1 text-[13.5px]">{x.ht || "(untitled)"}</span>
                    {x.pages?.length ? <span className="shrink-0 text-[11px] text-black/40">p. {x.pages.join(", ")}</span> : null}
                  </button>
                  {openSec === x.uid && <div className="whitespace-pre-wrap bg-[#fafaf7] px-6 py-3 text-[13px] leading-6 text-black/75">{x.text || "No text."}</div>}
                </div>
              ))}
            </div>
          </div>
        ))}

        {tab === "allied" && (related.length === 0 ? <Empty title="No allied standards recorded" desc="No normative references or citations for this standard exist in the graph yet." /> : (
          <div className="space-y-5">
            {Object.entries(groupedRel).sort(([a], [b]) => (a === "Normative reference" ? -1 : b === "Normative reference" ? 1 : 0)).map(([rel, items]) => (
              <div key={rel} className="card rounded-2xl p-4">
                <div className="label mb-3">{rel === "Normative reference" ? "Cites (normative references)" : rel === "Referenced by" ? "Cited by" : rel} · {items.length}</div>
                <div className="grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(300px,1fr))]">
                  {items.sort((a, b) => TYPE_ORDER.indexOf(a.type) - TYPE_ORDER.indexOf(b.type)).map((r) => (
                    <div key={r.is_number} className="flex items-start justify-between gap-3 rounded-lg border border-[var(--line)] p-2.5">
                      <div className="min-w-0">
                        <Link href={standardHref(r.is_number)} className="mono text-[13px] font-semibold text-[var(--blue)] no-underline hover:underline">{r.is_number}</Link>
                        <div className="line-clamp-2 text-[12px] leading-5 text-black/60">{r.title || "—"}</div>
                        <div className="mt-1.5 flex gap-1.5"><TypeBadge type={r.type} label={r.type_label} size="xs" /><IndexBadge indexed={r.indexed} /></div>
                      </div>
                      <button onClick={() => basket.toggle(r)} className={`shrink-0 rounded-md px-2 py-1 text-[11px] ${basket.has(r.is_number) ? "bg-[var(--blue)] text-white" : "border border-[var(--line)]"}`}>{basket.has(r.is_number) ? "✓ Added" : "+ Add"}</button>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ))}

        {tab === "compare" && <ComparePanel base={s.is_number} />}
        {tab === "graph" && <StandardGraph focus={s.is_number} height={540} />}

        {tab === "compliance" && (
          <div className="grid gap-5 md:grid-cols-2">
            <div className="card rounded-2xl p-5">
              <div className="flex items-center justify-between"><div className="label">Certification & compliance</div><span className="text-[10px] text-black/45">BIS compulsory certification lists</span></div>
              {comp.available ? (
                <div className="mt-3 space-y-3">
                  <div className={`flex items-center gap-2 rounded-lg px-3 py-2 text-[13px] font-medium ${comp.data.bis_certification?.mandatory ? "bg-[#fcf5e8] text-[#8a560b]" : "bg-black/[.04] text-black/65"}`}>
                    <Icon name="badge-check" size={16} />
                    {comp.data.hallmarking ? "Hallmarking is compulsory" : comp.data.crs ? "Compulsory registration (CRS) applies" : comp.data.bis_certification?.mandatory ? "BIS certification is compulsory" : "De-notified from compulsory certification"}
                  </div>
                  {(comp.data.records || []).slice(0, 4).map((r: any, i: number) => (
                    <dl key={i} className="rounded-lg border border-[var(--line)] px-3 py-1">
                      <Meta k="Scheme" v={r.scheme} />
                      <Meta k="Product" v={r.product} />
                      <Meta k="Category" v={r.category} />
                      <Meta k="Listed as" v={<span className="mono">{r.listed_as}</span>} />
                      <Meta k="Order" v={r.order ? r.order.slice(0, 160) + (r.order.length > 160 ? "…" : "") : undefined} />
                      <Meta k="Requirement" v={r.requirement} />
                      <Meta k="Source" v={r.source_url ? <a href={r.source_url} target="_blank" rel="noreferrer" className="text-[var(--blue)]">bis.gov.in</a> : undefined} />
                    </dl>
                  ))}
                </div>
              ) : <p className="mt-3 text-sm text-black/55">{comp.note || "No certification record for this standard yet."}</p>}
            </div>
            <div className="card rounded-2xl p-5">
              <div className="flex items-center justify-between"><div className="label">Version & revision</div>{rev.demo && <span className="text-[10px] text-black/45">Sample revision data</span>}</div>
              <dl className="mt-3">
                <Meta k="This edition" v={<span className="mono">{rev.is_number}</span>} />
                <Meta k="Latest in catalogue" v={<span className="mono">{rev.latest_edition}</span>} />
                <Meta k="Status" v={rev.status} />
                <Meta k="Superseded by" v={rev.data?.superseded_by} />
                <Meta k="Amendments" v={rev.data?.amendments?.length ? rev.data.amendments.map((a: any) => `No. ${a.no} (${a.date})`).join(", ") : undefined} />
              </dl>
              {rev.editions?.length > 1 && (
                <div className="mt-4">
                  <div className="label mb-2">Editions in catalogue</div>
                  <ol className="relative ml-2 border-l border-[var(--line)] pl-4">
                    {rev.editions.map((e: string) => (
                      <li key={e} className="mb-2 text-[13px]"><span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full" style={{ background: e === rev.latest_edition ? "var(--blue)" : "#c8ccd0" }} />
                        <Link href={standardHref(e)} className="mono no-underline hover:underline">{e}</Link>{e === rev.latest_edition ? <span className="ml-2 text-[11px] text-[var(--blue)]">latest</span> : null}</li>
                    ))}
                  </ol>
                </div>
              )}
              {rev.data?.history?.length ? <div className="mt-3 text-[12px] text-black/55">{rev.data.history.map((h: any) => `${h.edition}: ${h.note || ""}`).join(" → ")}</div> : null}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default function StandardPage() {
  return <Suspense fallback={null}><StandardInner /></Suspense>;
}
