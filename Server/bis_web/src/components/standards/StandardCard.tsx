"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import type { Recommendation } from "@/lib/types";
import { standardHref } from "@/lib/is";
import { TYPE_ORDER, typeMeta } from "@/lib/stdtypes";
import { useBasket } from "@/components/layout/providers";
import { IndexBadge, TypeBadge } from "@/components/ui/ui";
import { Icon } from "@/components/ui/Icon";

function ComplianceChip({ c }: { c?: Recommendation["compliance"] }) {
  if (!c?.available) return null;
  const label = c.hallmarking ? "Hallmarking mandatory" : c.crs ? "CRS registration mandatory" : c.mandatory ? "BIS certification mandatory" : (c as any).denotified ? "De-notified from compulsory certification" : "BIS certification";
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-[#ecd7b4] bg-[#fcf5e8] px-2 py-0.5 text-[10px] font-medium text-[#8a560b]" title={((c as any).schemes || []).join(", ")}>
      <Icon name="badge-check" size={11} strokeWidth={2} />{label}
    </span>
  );
}

export function StandardCard({ rec, compact = false, hideCatalogueNote = false }: { rec: Recommendation; compact?: boolean; hideCatalogueNote?: boolean }) {
  const basket = useBasket();
  const selected = basket.has(rec.is_number);
  const [showEv, setShowEv] = useState(false);
  const ev = rec.evidence || [];
  const related = rec.related || [];
  const matches = rec.matches || [];
  const m = typeMeta(rec.type);
  const section = (t: string) => <div className="mb-1 text-[10px] font-semibold uppercase tracking-[.12em] text-black/45">{t}</div>;

  return (
    <article className={`card group relative overflow-hidden rounded-xl transition ${selected ? "ring-2 ring-[var(--blue)]/60" : "hover:border-black/20"}`}>
      <div className="absolute inset-y-0 left-0 w-[3px]" style={{ background: m.color }} aria-hidden />
      <div className={compact ? "p-3.5 pl-4" : "p-4 pl-5"}>
        <div className="flex items-start justify-between gap-3">
          <Link href={standardHref(rec.is_number)} className="mono text-[15px] font-semibold text-[var(--blue)] no-underline hover:underline">{rec.is_number}</Link>
          {typeof rec.confidence === "number" && (
            <span className="flex shrink-0 items-center gap-2 text-[12px] text-black/60" title="How closely this standard matches the requirement">
              <span className="h-1.5 w-16 overflow-hidden rounded-full bg-black/[.08]"><span className="block h-full rounded-full" style={{ width: `${Math.round(rec.confidence * 100)}%`, background: m.color }} /></span>
              <span className="font-semibold text-black/75">{Math.round(rec.confidence * 100)}%</span>
            </span>
          )}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <TypeBadge type={rec.type} label={rec.type_label} size="xs" />
          <IndexBadge indexed={rec.indexed} />
          <ComplianceChip c={rec.compliance} />
          {rec.source === "exact" && <span className="rounded-full bg-[#e8eef5] px-2 py-0.5 text-[10px] font-medium text-[var(--blue)]">Exact IS match</span>}
        </div>
        <h3 className="mt-2 text-[15px] font-medium leading-snug">{rec.title}</h3>
        {rec.reason && <p className="mt-1 text-[13px] leading-5 text-black/60">{rec.reason}</p>}

        {!compact && matches.length > 0 && (
          <div className="mt-3 border-t border-[var(--line)] pt-2.5">
            {section("Why this matches")}
            <ul className="flex flex-wrap gap-x-4 gap-y-1">
              {matches.map((x) => (
                <li key={x} className="flex items-center gap-1.5 text-[12.5px] text-black/75"><Icon name="circle-check" size={14} className="text-[#1f6b4a]" />{x}</li>
              ))}
            </ul>
          </div>
        )}

        {!compact && (ev.length > 0 || (!rec.indexed && !hideCatalogueNote)) && (
          <div className="mt-2.5">
            {section("Evidence")}
            {ev.length > 0 ? (
              <>
                <button onClick={() => setShowEv((v) => !v)} className="flex items-center gap-1.5 text-left text-[12.5px] text-black/70 hover:text-black" aria-expanded={showEv}>
                  <Icon name="file-text" size={13} className="text-black/45" />
                  <span>§ {ev[0].section}{ev[0].pages?.length ? ` · p. ${ev[0].pages.join(", ")}` : ""}</span>
                  {ev.length > 1 && <span className="text-black/45">(+{ev.length - 1})</span>}
                  <Icon name={showEv ? "chevron-down" : "chevron-right"} size={13} className="text-[var(--blue)]" />
                </button>
                {showEv && (
                  <div className="mt-2 space-y-2">
                    {ev.map((e, i) => (
                      <blockquote key={i} className="rounded-lg border-l-2 border-[var(--blue)]/40 bg-[#f7f7f3] px-3 py-2 text-[12px] leading-5 text-black/70">
                        <div className="mb-0.5 font-medium text-black/75">§ {e.section}{e.pages?.length ? ` — page ${e.pages.join(", ")}` : ""}</div>
                        {e.snippet}
                      </blockquote>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <span className="text-[12px] text-black/50">Detailed indexed document unavailable — matched from the BIS catalogue.</span>
            )}
          </div>
        )}

        {!compact && related.length > 0 && (
          <div className="mt-2.5">
            {section("Related")}
            <div className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
              {related.slice(0, 5).map((r) => (
                <Link key={r.is_number} href={standardHref(r.is_number)} title={`${r.relation} · ${r.type_label}${r.title ? " · " + r.title : ""}`}
                  className="mono inline-flex items-center gap-1 rounded-md border border-[var(--line)] bg-white px-1.5 py-0.5 no-underline hover:border-black/30">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: typeMeta(r.type).color }} />{r.is_number.replace(/:\d{4}$/, "")}
                </Link>
              ))}
              {related.length > 5 && <span className="text-black/45">+{related.length - 5}</span>}
            </div>
          </div>
        )}

        <div className="mt-3.5 flex items-center gap-2">
          <button onClick={() => basket.toggle(rec)} aria-pressed={selected}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] font-medium transition ${selected ? "bg-[var(--blue)] text-white" : "border border-[var(--line)] bg-white hover:border-[var(--blue)] hover:text-[var(--blue)]"}`}>
            <Icon name={selected ? "circle-check" : "plus"} size={14} />{selected ? "In tender basket" : "Add to tender"}
          </button>
          <Link href={standardHref(rec.is_number)} className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[12.5px] text-black/60 no-underline hover:bg-black/[.04] hover:text-black">Explore <Icon name="arrow-right" size={13} /></Link>
        </div>
      </div>
    </article>
  );
}

/** Recommendations grouped by standard type, with tabs and select-all per group. */
export function RecommendationGroups({ recs, compact = false }: { recs: Recommendation[]; compact?: boolean }) {
  const basket = useBasket();
  const groups = useMemo(() => {
    const g = new Map<string, Recommendation[]>();
    for (const r of recs) g.set(r.type, [...(g.get(r.type) || []), r]);
    return TYPE_ORDER.filter((t) => g.has(t)).map((t) => ({ type: t, items: g.get(t)! }));
  }, [recs]);
  const [tab, setTab] = useState<string>("all");
  const visible = tab === "all" ? recs : groups.find((g) => g.type === tab)?.items || [];
  if (!recs.length) return null;
  const allSelected = visible.every((r) => basket.has(r.is_number));
  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5">
        <button onClick={() => setTab("all")} className={`rounded-full px-3 py-1 text-[12px] ${tab === "all" ? "bg-[var(--foreground)] text-white" : "bg-black/[.05] text-black/65 hover:bg-black/[.08]"}`}>All · {recs.length}</button>
        {groups.map((g) => {
          const m = typeMeta(g.type);
          const active = tab === g.type;
          return (
            <button key={g.type} onClick={() => setTab(g.type)} aria-pressed={active} className="rounded-full px-3 py-1 text-[12px] transition"
              style={active ? { background: m.color, color: "#fff" } : { background: m.bg, color: m.color }}>
              {m.label} · {g.items.length}
            </button>
          );
        })}
        <button onClick={() => visible.forEach((r) => (allSelected ? basket.remove(r.is_number) : basket.add(r)))}
          className="ml-auto text-[12px] text-[var(--blue)] hover:underline">{allSelected ? "Deselect these" : "Select all shown"}</button>
      </div>
      {recs.some((r) => !r.indexed) && <p className="mt-2 text-[12px] text-black/60">{recs.filter((r) => !r.indexed).length} of {recs.length} matched from the BIS catalogue only — their detailed indexed documents are not available yet, so no clause evidence is shown for them.</p>}
      <div className="mt-3 space-y-2.5">
        {visible.map((r) => <StandardCard key={r.is_number} rec={r} compact={compact} hideCatalogueNote />)}
      </div>
    </div>
  );
}
