"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { normalizeIs, standardHref } from "@/lib/is";
import { typeMeta } from "@/lib/stdtypes";
import { useBasket } from "@/components/layout/providers";
import { Icon } from "@/components/ui/Icon";
import { ErrorBox, IndexBadge, ProgressSteps, TypeBadge } from "@/components/ui/ui";

const ROWS: [string, string, string][] = [
  ["scope", "Scope", "scan-search"],
  ["product", "Product form", "package"],
  ["testing", "Testing", "flask-conical"],
  ["application", "Application", "wrench"],
  ["sampling", "Sampling & marking", "test-tube-diagonal"],
];

export default function ComparePanel({ base }: { base: string }) {
  const basket = useBasket();
  const [cands, setCands] = useState<any[] | null>(null);
  const [other, setOther] = useState("");
  const [typed, setTyped] = useState("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { api.compareCandidates(base).then(setCands).catch(() => setCands([])); }, [base]);

  const run = async (b: string) => {
    if (!b) return;
    setOther(b); setLoading(true); setError(""); setData(null);
    try { setData(await api.compare(base, b)); } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  };
  const basketOthers = basket.items.filter((x) => x.is_number !== base);
  const shared = new Set<string>(data?.shared_references || []);

  return (
    <div className="space-y-4">
      <div className="card rounded-2xl p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mono text-[14px] font-semibold text-[var(--blue)]">{base}</span>
          <Icon name="git-compare" size={16} className="text-black/40" />
          <select value={other} onChange={(e) => run(e.target.value)} className="field max-w-[380px] py-2 text-[13px]" aria-label="Standard to compare with">
            <option value="">Choose a standard to compare…</option>
            {basketOthers.length > 0 && <optgroup label="In your tender basket">{basketOthers.map((x) => <option key={x.is_number} value={x.is_number}>{x.is_number} — {x.title.slice(0, 60)}</option>)}</optgroup>}
            {cands && cands.length > 0 && <optgroup label="Other editions, same committee & related">{cands.map((x) => <option key={x.is_number} value={x.is_number}>{x.is_number} — {x.title.slice(0, 60)}</option>)}</optgroup>}
          </select>
          <form onSubmit={(e) => { e.preventDefault(); if (typed.trim()) run(normalizeIs(typed)); }} className="flex gap-1.5">
            <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="or type an IS number" className="field w-[180px] py-2 text-[13px]" aria-label="IS number to compare" />
            <button className="rounded-lg bg-[var(--blue)] px-3 text-[13px] font-medium text-white">Compare</button>
          </form>
        </div>
        <p className="mt-2 text-[12px] text-black/50">Useful when several candidate standards could apply: each aspect is pulled from the indexed text of both documents.</p>
      </div>

      {error && <ErrorBox message={error} />}
      {loading && <div className="card rounded-2xl p-5"><ProgressSteps steps={["Resolving both standards", "Retrieving scope, product and testing clauses", "Collecting normative references", "Summarising differences"]} interval={2500} /></div>}

      {data && (
        <div className="card overflow-x-auto rounded-2xl">
          <table className="w-full min-w-[720px] table-fixed text-[13px]">
            <colgroup><col className="w-[160px]" /><col /><col /></colgroup>
            <thead>
              <tr className="border-b border-[var(--line)] align-top">
                <th className="p-4 text-left text-[11px] font-semibold uppercase tracking-[.1em] text-black/45">Aspect</th>
                {data.standards.map((s: any) => (
                  <th key={s.is_number} className="p-4 text-left font-normal">
                    <Link href={standardHref(s.is_number)} className="mono text-[15px] font-semibold no-underline hover:underline" style={{ color: typeMeta(s.type).color }}>{s.is_number}</Link>
                    <div className="mt-0.5 line-clamp-2 text-[12.5px] leading-5 text-black/70">{s.title}</div>
                    <div className="mt-1.5 flex flex-wrap gap-1.5"><TypeBadge type={s.type} label={s.type_label} size="xs" /><IndexBadge indexed={s.indexed} /></div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {ROWS.map(([key, label, icon]) => (
                <tr key={key} className="border-b border-[var(--line)] align-top">
                  <td className="p-4"><span className="flex items-center gap-2 font-medium"><Icon name={icon} size={15} className="text-black/45" />{label}</span></td>
                  {data.standards.map((s: any) => {
                    const a = s.aspects[key];
                    return (
                      <td key={s.is_number} className="p-4 leading-5">
                        {!s.indexed ? <span className="text-black/45">Catalogue only — detailed text not indexed</span>
                          : !a.evidence ? <span className="text-black/45">Not stated in indexed text</span>
                          : <>
                              <div className="text-black/80">{a.summary || a.evidence.snippet.slice(0, 220) + (a.evidence.snippet.length > 220 ? "…" : "")}</div>
                              <div className="mt-1 text-[11.5px] text-black/45">§ {a.evidence.section}{a.evidence.pages?.length ? ` · p. ${a.evidence.pages.join(", ")}` : ""}</div>
                            </>}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr className="border-b border-[var(--line)] align-top">
                <td className="p-4"><span className="flex items-center gap-2 font-medium"><Icon name="link-2" size={15} className="text-black/45" />References</span></td>
                {data.standards.map((s: any) => (
                  <td key={s.is_number} className="p-4">
                    {s.references.length === 0 ? <span className="text-black/45">None recorded</span> : (
                      <div className="flex flex-wrap gap-1">
                        {s.references.map((r: any) => (
                          <Link key={r.is_number} href={standardHref(r.is_number)} title={r.title}
                            className={`mono rounded-md border px-1.5 py-0.5 text-[11px] no-underline ${shared.has(r.is_number) ? "border-[var(--blue)] bg-[#e8eef5] text-[var(--blue)]" : "border-[var(--line)]"}`}>{r.is_number}</Link>
                        ))}
                      </div>
                    )}
                  </td>
                ))}
              </tr>
              <tr className="align-top">
                <td className="p-4"><span className="flex items-center gap-2 font-medium"><Icon name="badge-check" size={15} className="text-black/45" />Certification</span></td>
                {data.standards.map((s: any) => (
                  <td key={s.is_number} className="p-4">{s.compliance?.available ? <span>{(s.compliance.schemes || []).join(", ")}{s.compliance.mandatory ? " — compulsory" : ""}</span> : <span className="text-black/45">Not under a compulsory scheme</span>}</td>
                ))}
              </tr>
            </tbody>
          </table>
          {shared.size > 0 && <p className="border-t border-[var(--line)] px-4 py-2.5 text-[12px] text-black/55"><span className="font-medium text-[var(--blue)]">{shared.size} shared references</span> are highlighted.</p>}
        </div>
      )}
    </div>
  );
}
