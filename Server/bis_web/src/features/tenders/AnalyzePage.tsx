"use client";

import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { standardHref } from "@/lib/is";
import { useBasket } from "@/components/layout/providers";
import { StandardCard } from "@/components/standards/StandardCard";
import { Empty, ErrorBox, IndexBadge, Notice, PageHeader, ProgressSteps, Spinner, TypeBadge } from "@/components/ui/ui";
import { useTitle } from "@/lib/useTitle";
import { Icon } from "@/components/ui/Icon";

const STATUS: Record<string, { label: string; cls: string }> = {
  indexed: { label: "Indexed", cls: "bg-[#eef7f2] text-[#1f6b4a]" },
  catalogue_only: { label: "Catalogue only", cls: "bg-black/[.05] text-black/60" },
  not_in_catalogue: { label: "Not in catalogue", cls: "bg-[#fbefed] text-[var(--red)]" },
};

function Tile({ label, value, tone }: { label: string; value: number; tone?: "warn" | "bad" | "ok" }) {
  const c = tone === "bad" ? "text-[var(--red)]" : tone === "warn" ? "text-[#9a5b0c]" : tone === "ok" ? "text-[#1f6b4a]" : "";
  return <div className="bg-white px-4 py-3.5"><div className="label text-[10px]">{label}</div><div className={`display-font mt-1 text-[26px] leading-none ${c}`}>{value}</div></div>;
}

function Section({ title, count, children, tone }: { title: string; count?: number; children: React.ReactNode; tone?: string }) {
  return (
    <section className="card rounded-2xl p-5">
      <h2 className="mb-3 flex items-center gap-2 text-[15px] font-semibold">{tone && <span className="h-2 w-2 rounded-full" style={{ background: tone }} />}{title}{count !== undefined && <span className="text-black/40">· {count}</span>}</h2>
      {children}
    </section>
  );
}

function AnalyzeInner() {
  useTitle("Analyze tender");
  const params = useSearchParams();
  const router = useRouter();
  const basket = useBasket();
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [loadingSaved, setLoadingSaved] = useState(false);
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const id = params.get("id");
  useEffect(() => {
    if (!id || report?.tender_id === id) return;
    setLoadingSaved(true);
    api.tender(id).then(setReport).catch((e) => setError(e.message)).finally(() => setLoadingSaved(false));
  }, [id, report?.tender_id]);

  const run = async () => {
    if (!file) return;
    setBusy(true); setError(""); setReport(null);
    try {
      const r = await api.analyzeTender(file);
      setReport(r);
      router.replace(`/analyze?id=${r.tender_id}`, { scroll: false });
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const pick = (f?: File | null) => { if (f) { setFile(f); setError(""); } };
  const useSample = async () => {
    const blob = await fetch("/samples/sample_tender_pwd_kota.pdf").then((r) => r.blob());
    pick(new File([blob], "sample_tender_pwd_kota.pdf", { type: "application/pdf" }));
  };

  const s = report?.summary;
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="Tender review" title="Analyze a tender document"
        desc="Upload an existing tender PDF. The review extracts every IS reference, checks it against the BIS catalogue and editions, and flags missing standards, ambiguous clauses and incomplete requirements." />

      {!report && (
        <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
          <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files?.[0]); }}
            className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-14 text-center transition ${drag ? "border-[var(--blue)] bg-[#eef3f8]" : "border-black/15 bg-white"}`}>
            <div className="text-[15px] font-medium">{file ? file.name : "Drop a tender PDF here"}</div>
            <div className="mt-1 text-xs text-black/50">{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : "PDF with selectable text, up to 25 MB"}</div>
            <input ref={inputRef} type="file" accept="application/pdf,.pdf" className="hidden" onChange={(e) => pick(e.target.files?.[0])} aria-label="Tender PDF" />
            <div className="mt-5 flex gap-2">
              <button onClick={() => inputRef.current?.click()} disabled={busy} className="rounded-lg border border-[var(--line)] bg-white px-4 py-2 text-sm disabled:opacity-40">{file ? "Choose another" : "Choose file"}</button>
              <button onClick={run} disabled={!file || busy} className="rounded-lg bg-[var(--blue)] px-4 py-2 text-sm font-medium text-white disabled:opacity-40">{busy ? <span className="inline-flex items-center gap-2"><Spinner /> Analyzing…</span> : "Analyze tender"}</button>
            </div>
            {!file && <button onClick={useSample} className="mt-3 text-xs text-[var(--blue)] hover:underline">No tender handy? Try a sample PWD tender</button>}
            {busy && <div className="mt-5 text-left"><ProgressSteps steps={["Reading tender", "Finding referenced IS numbers", "Checking available standards", "Finding related standards", "Reviewing clauses", "Building coverage matrix"]} interval={5000} /></div>}
          </div>
          <div className="card rounded-2xl p-5 text-[13px] leading-6 text-black/65">
            <div className="label mb-2">What the review checks</div>
            <ul className="list-disc space-y-1 pl-4">
              <li>Every IS number cited, in any spelling</li><li>Whether each is in the catalogue and indexed</li>
              <li>Outdated editions and undated references</li><li>Missing product, test and allied standards</li>
              <li>Ambiguous or unenforceable clauses</li><li>Incomplete testing, acceptance and warranty terms</li>
            </ul>
          </div>
        </div>
      )}
      {error && <div className="mt-4"><ErrorBox message={error} /></div>}
      {loadingSaved && <div className="flex items-center gap-2 text-sm text-black/50"><Spinner /> Loading review…</div>}

      {report && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-[15px] font-semibold">{report.filename}</div>
              <div className="text-xs text-black/50">{report.pages} pages{report.product ? ` · ${report.product}` : ""}</div>
            </div>
            <div className="flex gap-2">
              <a href={api.sourceUrl(report.tender_id)} target="_blank" rel="noreferrer" className="rounded-lg border border-[var(--line)] bg-white px-3 py-1.5 text-sm no-underline">Open uploaded PDF</a>
              <button onClick={() => { setReport(null); setFile(null); router.replace("/analyze"); }} className="rounded-lg border border-[var(--line)] bg-white px-3 py-1.5 text-sm">Analyze another</button>
            </div>
          </div>
          {report.warning && <Notice tone="warn">{report.warning}</Notice>}
          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-[var(--line)] bg-[var(--line)] sm:grid-cols-4 lg:grid-cols-8">
            <Tile label="IS references" value={s.total_mentioned} />
            <Tile label="Indexed" value={s.indexed} />
            <Tile label="Catalogue only" value={s.catalogue_only} />
            <Tile label="Not in catalogue" value={s.not_in_catalogue} tone={s.not_in_catalogue ? "bad" : undefined} />
            <Tile label="Outdated" value={s.revision_warnings} tone={s.revision_warnings ? "bad" : undefined} />
            <Tile label="Suggested adds" value={s.missing_count} tone={s.missing_count ? "warn" : undefined} />
            <Tile label="Ambiguities" value={s.ambiguities} tone={s.ambiguities ? "warn" : undefined} />
            <Tile label="Gaps" value={s.incomplete} tone={s.incomplete ? "warn" : undefined} />
          </div>

          {report.coverage?.length > 0 && (
            <Section title="Tender coverage matrix" tone="var(--blue)">
              <p className="-mt-1 mb-3 text-[12.5px] text-black/55">What the tender needs to pin down, which standard or clause covers it, and where the evidence is.</p>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-[13px]">
                  <thead><tr className="border-b border-[var(--line)] text-left text-[11px] uppercase tracking-wider text-black/45">
                    <th className="py-2 pr-3">Requirement</th><th className="pr-3">Standard</th><th className="pr-3">Evidence</th><th className="pr-3">Status</th></tr></thead>
                  <tbody>{report.coverage.map((c: any) => {
                    const st = c.status === "ok" ? { icon: "circle-check", cls: "text-[#1f6b4a]", label: "Covered" }
                      : c.status === "partial" ? { icon: "triangle-alert", cls: "text-[#9a5b0c]", label: "Weak" } : { icon: "circle-x", cls: "text-[var(--red)]", label: "Missing" };
                    return (
                      <tr key={c.key} className="border-b border-[var(--line)] align-top last:border-0">
                        <td className="py-2.5 pr-3 font-medium">{c.requirement}</td>
                        <td className="py-2.5 pr-3">{c.standard ? <Link href={standardHref(c.standard)} className="mono text-[var(--blue)] no-underline hover:underline">{c.standard}</Link> : <span className="text-black/35">—</span>}</td>
                        <td className="py-2.5 pr-3 text-[12.5px] text-black/65">
                          {c.evidence ? <span>§ {c.evidence.section}{c.evidence.pages?.length ? ` · p. ${c.evidence.pages.join(", ")}` : ""}</span>
                            : c.clause ? <span className="italic">“{c.clause.slice(0, 110)}{c.clause.length > 110 ? "…" : ""}”</span> : <span className="text-black/35">—</span>}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span className={`flex items-center gap-1.5 font-medium ${st.cls}`}><Icon name={st.icon} size={16} />{st.label}</span>
                          <div className="mt-0.5 max-w-[280px] text-[11.5px] leading-4 text-black/55">{c.note}</div>
                          {c.suggestion && <button onClick={() => basket.add({ is_number: c.suggestion.is_number, title: c.suggestion.title, type: "general", type_label: "General", indexed: false })}
                            className="mt-1 inline-flex items-center gap-1 text-[11.5px] text-[var(--blue)] hover:underline"><Icon name="plus" size={12} />Consider {c.suggestion.is_number}</button>}
                        </td>
                      </tr>);
                  })}</tbody>
                </table>
              </div>
            </Section>
          )}

          <Section title="Referenced standards" count={report.mentioned_standards.length}>
            {report.mentioned_standards.length === 0 ? <Empty title="No IS references found" desc="The tender does not cite any Indian Standard — see the suggested standards below." /> : (
              <div className="overflow-x-auto">
                <table className="w-full text-[13px]">
                  <thead><tr className="border-b border-[var(--line)] text-left text-[11px] uppercase tracking-wider text-black/45"><th className="py-2 pr-3">As cited</th><th className="pr-3">Catalogue match</th><th className="pr-3">Type</th><th className="pr-3">Status</th><th className="pr-3">Uses</th><th /></tr></thead>
                  <tbody>{report.mentioned_standards.map((r: any) => (
                    <tr key={r.is_number} className="border-b border-[var(--line)] align-top last:border-0">
                      <td className="mono py-2.5 pr-3 font-semibold">{r.is_number}</td>
                      <td className="py-2.5 pr-3">{r.catalogue_id ? <><Link href={standardHref(r.catalogue_id)} className="mono text-[var(--blue)] no-underline hover:underline">{r.catalogue_id}</Link><div className="line-clamp-1 text-[12px] text-black/55">{r.title}</div></> : r.similar?.length ? <div className="text-[12px] text-black/55">Not found as cited. Related: {r.similar.slice(0, 2).map((x: string) => <Link key={x} href={standardHref(x)} className="mono mr-1.5 text-[var(--blue)] no-underline hover:underline">{x}</Link>)}</div> : <span className="text-black/45">No such standard</span>}</td>
                      <td className="py-2.5 pr-3">{r.catalogue_id ? <TypeBadge type={r.type} label={r.type_label} size="xs" /> : null}</td>
                      <td className="py-2.5 pr-3">{(() => { const w = report.revision_warnings.find((x: any) => x.referenced === r.is_number); return w
                        ? <span className="whitespace-nowrap rounded-full bg-[#fcf0dc] px-2 py-0.5 text-[11px] font-medium text-[#8a560b]" title={w.message}>Outdated → {String(w.current).split(",")[0]}</span>
                        : <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium ${STATUS[r.status]?.cls}`}>{STATUS[r.status]?.label}</span>; })()}</td>
                      <td className="py-2.5 pr-3 text-black/55">{r.occurrences}</td>
                      <td className="py-2.5 text-right">{r.catalogue_id && <button onClick={() => basket.toggle({ is_number: r.catalogue_id, title: r.title, type: r.type, type_label: r.type_label, indexed: r.indexed })} className={`rounded-md px-2 py-1 text-[11px] ${basket.has(r.catalogue_id) ? "bg-[var(--blue)] text-white" : "border border-[var(--line)]"}`}>{basket.has(r.catalogue_id) ? "✓ Added" : "Add"}</button>}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            )}
          </Section>

          {(report.revision_warnings.length > 0 || report.undated_references?.length > 0) && (
            <Section title={`Outdated references · ${report.revision_warnings.length}${report.undated_references?.length ? ` · undated ${report.undated_references.length}` : ""}`} tone="var(--red)">
              <ul className="space-y-2 text-[13px]">
                {report.revision_warnings.map((w: any, i: number) => (
                  <li key={i} className="rounded-lg border border-[#e6c3bf] bg-[#fdf6f5] px-3 py-2"><span className="mono font-semibold">{w.referenced}</span> → <span className="mono font-semibold">{w.current}</span> <span className="text-black/60">— {w.message}</span></li>))}
                {(report.undated_references || []).map((u: any) => (
                  <li key={u.is_number} className="rounded-lg border border-[#ecd7b4] bg-[#fcf8ef] px-3 py-2"><span className="mono font-semibold">{u.is_number}</span> <span className="text-black/60">— {u.message}</span></li>))}
              </ul>
            </Section>
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            <Section title="Ambiguous clauses" count={report.ambiguities.length} tone="#b5690e">
              {report.ambiguities.length === 0 ? <p className="text-[13px] text-black/50">None detected.</p> : (
                <ul className="space-y-3">{report.ambiguities.map((a: any, i: number) => (
                  <li key={i} className="text-[13px] leading-5">
                    {a.clause && <div className="mb-0.5 rounded bg-black/[.04] px-2 py-1 text-[12px] italic text-black/65">“{a.clause}”</div>}
                    <div>{a.issue}</div>{a.suggestion && <div className="mt-0.5 text-[12px] text-[#1f6b4a]">Suggestion: {a.suggestion}</div>}
                  </li>))}</ul>
              )}
            </Section>
            <Section title="Incomplete requirements" count={report.incomplete?.length || 0} tone="#b5690e">
              {!report.incomplete?.length ? <p className="text-[13px] text-black/50">None detected.</p> : (
                <ul className="space-y-2.5">{report.incomplete.map((a: any, i: number) => (
                  <li key={i} className="text-[13px] leading-5"><span className="mr-1.5 rounded bg-[#f7eddc] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#9a5b0c]">{a.area || "gap"}</span>{a.issue}</li>))}</ul>
              )}
            </Section>
          </div>

          <Section title="Suggested additional standards" count={report.missing_standards.length + (report.allied_missing?.length || 0)} tone="var(--blue)">
            {report.missing_standards.length === 0 && !report.allied_missing?.length ? <p className="text-[13px] text-black/50">No additional standards suggested.</p> : (
              <div className="space-y-4">
                {report.allied_missing?.length > 0 && (
                  <div>
                    <div className="label mb-2">Normative references of cited standards, not cited in the tender</div>
                    <div className="grid gap-2 md:grid-cols-2">{report.allied_missing.map((x: any) => (
                      <div key={x.is_number} className="flex items-start justify-between gap-3 rounded-lg border border-[var(--line)] p-3">
                        <div className="min-w-0"><Link href={standardHref(x.is_number)} className="mono text-[13px] font-semibold text-[var(--blue)] no-underline">{x.is_number}</Link>
                          <div className="line-clamp-1 text-[12px] text-black/60">{x.title}</div><div className="mt-0.5 text-[11px] text-black/45">Required by {x.required_by}</div>
                          <div className="mt-1.5 flex gap-1.5"><TypeBadge type={x.type} label={x.type_label} size="xs" /><IndexBadge indexed={x.indexed} /></div></div>
                        <button onClick={() => basket.toggle(x)} className={`shrink-0 rounded-md px-2 py-1 text-[11px] ${basket.has(x.is_number) ? "bg-[var(--blue)] text-white" : "border border-[var(--line)]"}`}>{basket.has(x.is_number) ? "✓" : "+ Add"}</button>
                      </div>))}</div>
                  </div>
                )}
                {report.missing_standards.length > 0 && (
                  <div>
                    <div className="label mb-2">Relevant to the tender&apos;s requirements</div>
                    <div className="space-y-2.5">{report.missing_standards.map((r: any) => <StandardCard key={r.is_number} rec={r} />)}</div>
                  </div>
                )}
              </div>
            )}
          </Section>

          {report.requirements.length > 0 && (
            <Section title="Technical requirements found" count={report.requirements.length}>
              <ul className="grid list-disc gap-x-8 gap-y-1 pl-4 text-[13px] leading-5 text-black/70 md:grid-cols-2">{report.requirements.map((r: string, i: number) => <li key={i}>{r}</li>)}</ul>
            </Section>
          )}
        </div>
      )}
    </div>
  );
}

export default function AnalyzePage() {
  return <Suspense fallback={null}><AnalyzeInner /></Suspense>;
}
