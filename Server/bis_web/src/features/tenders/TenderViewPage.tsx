"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { standardHref } from "@/lib/is";
import { useTitle } from "@/lib/useTitle";
import Markdown from "@/components/ui/Markdown";
import { Btn, ErrorBox, IndexBadge, Notice, Skeleton, Spinner, TypeBadge } from "@/components/ui/ui";

const TABS = [["doc", "Tender document"], ["latex", "LaTeX source"], ["pdf", "PDF"]] as const;

function TenderInner() {
  const id = useSearchParams().get("id") || "";
  const [t, setT] = useState<any>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("doc");
  const [latex, setLatex] = useState("");
  const [dirty, setDirty] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const [compileMsg, setCompileMsg] = useState("");
  const [pdfVersion, setPdfVersion] = useState(0);
  useTitle(t?.title || "Tender");

  useEffect(() => {
    if (!id) return;
    api.tender(id).then((r) => { setT(r); setLatex(r.latex || ""); if (r.pdf_available) setPdfVersion(1); }).catch((e) => setError(e.message));
  }, [id]);

  const compile = async () => {
    setCompiling(true); setCompileMsg("");
    try {
      if (dirty) { await api.saveLatex(id, latex); setDirty(false); }
      const r = await api.compileTender(id);
      if (r.available) { setPdfVersion((v) => v + 1); setT((x: any) => ({ ...x, pdf_available: true })); setTab("pdf"); }
      else setCompileMsg(r.message || "Compilation failed.");
    } catch (e: any) { setCompileMsg(e.message); } finally { setCompiling(false); }
  };

  if (error) return <div className="mx-auto max-w-3xl"><ErrorBox message={error} /></div>;
  if (!t) return <div className="mx-auto max-w-5xl space-y-3"><Skeleton className="h-8 w-80" /><Skeleton className="h-96" /></div>;
  const g = t.generated || {};

  return (
    <div className="mx-auto max-w-6xl">
      <div className="text-xs text-black/45"><Link href="/tender" className="no-underline hover:underline">My tenders</Link> / {t.title || t.input?.title}</div>
      <header className="mt-2 flex flex-wrap items-end justify-between gap-4 border-b border-[var(--line)] pb-5">
        <div>
          <div className="label">{t.organization || t.input?.organization}</div>
          <h1 className="display-font mt-1 text-[30px] leading-tight tracking-tight">{t.title || t.input?.title}</h1>
          <div className="mt-1 text-xs text-black/50">{t.standards?.length} standards · AI-drafted — review before issue · Ref. {t.tender_id.toUpperCase()}</div>
        </div>
        <div className="flex flex-wrap gap-2">
          {t.pdf_available && !dirty
            ? <a href={api.pdfUrl(id, true)} className="inline-flex items-center rounded-lg bg-[var(--blue)] px-3.5 py-2 text-sm font-medium text-white no-underline">Download PDF</a>
            : <Btn onClick={compile} disabled={compiling}>{compiling ? <><Spinner /> Compiling…</> : dirty ? "Save & recompile PDF" : "Compile PDF"}</Btn>}
          <a href={`data:application/x-tex;charset=utf-8,${encodeURIComponent(latex)}`} download={`${t.tender_id}.tex`} className="inline-flex items-center rounded-lg border border-[var(--line)] bg-white px-3.5 py-2 text-sm no-underline">Download .tex</a>
        </div>
      </header>
      {t.warning && <div className="mt-4"><Notice tone="warn">{t.warning}</Notice></div>}
      {compileMsg && <div className="mt-4"><ErrorBox message={`PDF compilation failed: ${compileMsg.slice(-600)}`} /></div>}

      <nav className="mt-5 flex gap-1 border-b border-[var(--line)]" role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-[var(--blue)] font-medium text-[var(--blue)]" : "border-transparent text-black/55 hover:text-black"}`}>
            {label}{k === "pdf" && t.pdf_available ? " · ready" : ""}{k === "latex" && dirty ? " · edited" : ""}
          </button>
        ))}
      </nav>

      <div className="mt-6">
        {tab === "doc" && (
          <div className="grid gap-5 lg:grid-cols-[1fr_300px]">
            <article className="card rounded-2xl px-8 py-7">
              {g.summary && <p className="display-font text-[17px] leading-7 text-black/75">{g.summary}</p>}
              <div className="mt-6 space-y-6">
                {(g.sections || []).map((s: any, i: number) => (
                  <section key={i}>
                    <h2 className="text-[15px] font-semibold"><span className="mr-2 text-black/35">{i + 1}.</span>{s.heading}</h2>
                    <div className="mt-1.5 text-black/80"><Markdown>{String(s.body || "")}</Markdown></div>
                  </section>
                ))}
              </div>
            </article>
            <aside className="card h-fit rounded-2xl p-4">
              <div className="label mb-3">Applicable standards</div>
              <div className="space-y-2.5">
                {(t.standards || []).map((s: any) => (
                  <div key={s.is_number}>
                    <Link href={standardHref(s.is_number)} className="mono text-[12.5px] font-semibold text-[var(--blue)] no-underline hover:underline">{s.is_number}</Link>
                    <div className="line-clamp-2 text-[12px] text-black/55">{s.title}</div>
                    <div className="mt-1 flex gap-1.5"><TypeBadge type={s.type} label={s.type_label} size="xs" /><IndexBadge indexed={s.indexed} /></div>
                  </div>
                ))}
              </div>
              {t.evidence?.length ? <div className="mt-4 border-t border-[var(--line)] pt-3 text-[11px] text-black/45">Drafted using {t.evidence.length} evidence excerpts from indexed standards.</div> : null}
            </aside>
          </div>
        )}
        {tab === "latex" && (
          <div>
            <div className="mb-2 flex items-center justify-between text-xs text-black/50">
              <span>Edit the source if needed, then compile.</span>
              {dirty && <button onClick={async () => { await api.saveLatex(id, latex); setDirty(false); }} className="text-[var(--blue)]">Save changes</button>}
            </div>
            <textarea value={latex} onChange={(e) => { setLatex(e.target.value); setDirty(true); }} spellCheck={false} aria-label="LaTeX source"
              className="mono h-[62vh] w-full rounded-2xl border border-[var(--line)] bg-[#1d2127] p-4 text-[12px] leading-5 text-[#e7e9ea] outline-none" />
          </div>
        )}
        {tab === "pdf" && (t.pdf_available ? (
          <div>
            <div className="mb-2 flex items-center justify-between text-xs text-black/55">
              <span>Preview not showing? <a href={api.pdfUrl(id)} target="_blank" rel="noreferrer" className="text-[var(--blue)]">Open the PDF in a new tab</a>.</span>
              <button onClick={compile} disabled={compiling} className="text-[var(--blue)] disabled:opacity-50">{compiling ? "Recompiling…" : "Recompile"}</button>
            </div>
            <iframe key={pdfVersion} src={`${api.pdfUrl(id)}#v=${pdfVersion}`} title="Tender PDF" className="h-[78vh] w-full rounded-2xl border border-[var(--line)] bg-white" />
          </div>
        ) : (
          <div className="card rounded-2xl p-10 text-center">
            <p className="text-sm text-black/60">The PDF has not been compiled yet.</p>
            <Btn onClick={compile} disabled={compiling} className="mt-4">{compiling ? <><Spinner /> Compiling…</> : "Compile PDF"}</Btn>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function TenderViewPage() {
  return <Suspense fallback={null}><TenderInner /></Suspense>;
}
