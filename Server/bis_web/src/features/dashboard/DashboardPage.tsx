"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { standardHref } from "@/lib/is";
import { useAuth, useBasket } from "@/components/layout/providers";
import { ActivityList } from "@/components/activity/ActivityList";
import StoryLanding from "@/components/landing/Landing";
import { Empty, ErrorBox, IndexBadge, LinkBtn, Skeleton, TypeBadge, timeAgo } from "@/components/ui/ui";

function Ask({ big = false }: { big?: boolean }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const go = () => router.push(q.trim() ? `/chat?q=${encodeURIComponent(q.trim())}` : "/chat");
  return (
    <form onSubmit={(e) => { e.preventDefault(); go(); }} className="flex gap-2">
      <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Describe your procurement requirement"
        placeholder="Describe what you need to procure — e.g. “LED street lights for a municipal road”"
        className={`field ${big ? "py-3.5 text-[15px]" : ""}`} />
      <button className="shrink-0 rounded-xl bg-[var(--blue)] px-5 text-sm font-medium text-white">Ask →</button>
    </form>
  );
}

function Stat({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="bg-white px-5 py-4">
      <div className="label">{label}</div>
      <div className="display-font mt-1 text-[28px] leading-none">{value ?? "—"}</div>
      {sub && <div className="mt-1.5 text-[11px] text-black/45">{sub}</div>}
    </div>
  );
}

function Panel({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="card rounded-2xl p-5">
      <div className="mb-3 flex items-center justify-between"><h2 className="text-[15px] font-semibold">{title}</h2>{action}</div>
      {children}
    </section>
  );
}


function Dashboard({ meta }: { meta: any }) {
  const { user } = useAuth();
  const basket = useBasket();
  const [d, setD] = useState<any>(null);
  const [error, setError] = useState("");
  const load = () => { setError(""); api.dashboard().then(setD).catch((e) => setError(e.message)); };
  useEffect(load, []);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="label">{new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1 className="display-font mt-1 text-[34px] tracking-tight">{greet}, {user?.name?.split(" ")[0]}</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <LinkBtn href="/tender/create" variant={basket.items.length ? "primary" : "secondary"}>Build tender{basket.items.length ? ` · ${basket.items.length}` : ""}</LinkBtn>
          <LinkBtn href="/analyze" variant="secondary">Analyze a tender PDF</LinkBtn>
          <LinkBtn href="/search" variant="secondary">Search standards</LinkBtn>
        </div>
      </header>
      <div className="card rounded-2xl p-4"><Ask /></div>

      {error && <ErrorBox message={error} onRetry={load} />}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-[var(--line)] bg-[var(--line)] md:grid-cols-5 [&>*:last-child]:col-span-2 md:[&>*:last-child]:col-span-1">
        <Stat label="Chats" value={d?.counts.chats} />
        <Stat label="Tenders" value={d?.counts.tenders} />
        <Stat label="Analyses" value={d?.counts.analyses} />
        <Stat label="Catalogue" value={meta?.standards?.toLocaleString?.()} sub="standards" />
        <Stat label="Indexed" value={meta?.indexed_standards} sub="with full text" />
      </div>

      {!d ? <div className="grid gap-5 lg:grid-cols-2"><Skeleton className="h-56" /><Skeleton className="h-56" /></div> : (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
          <div className="min-w-0 space-y-5">
            <Panel title="Recent chats" action={<Link href="/chat" className="text-[13px] text-[var(--blue)] no-underline hover:underline">New chat →</Link>}>
              {d.chats.length === 0 ? <Empty title="No conversations yet" desc="Ask the assistant about a product or an IS number." /> : (
                <div className="divide-y divide-[var(--line)]">
                  {d.chats.map((c: any) => (
                    <Link key={c.id} href={`/chat?session=${c.id}`} className="flex items-center justify-between gap-3 py-2.5 no-underline hover:text-[var(--blue)]">
                      <span className="truncate text-[14px]">{c.title}</span><span className="shrink-0 text-[11px] text-black/40">{timeAgo(c.updated_at)}</span>
                    </Link>
                  ))}
                </div>
              )}
            </Panel>
            <Panel title="Tenders & drafts" action={<Link href="/tender" className="text-[13px] text-[var(--blue)] no-underline hover:underline">All tenders →</Link>}>
              {d.tenders.length === 0 && d.drafts.length === 0 && d.analyses.length === 0 ? <Empty title="No tenders yet" desc="Select standards in the assistant, then build a tender." /> : (
                <div className="divide-y divide-[var(--line)]">
                  {d.drafts.filter((x: any) => x.status !== "generated").map((x: any) => (
                    <Link key={x.id} href={`/tender/create?draft=${x.id}`} className="flex items-center justify-between gap-3 py-2.5 no-underline">
                      <span className="flex min-w-0 items-center gap-2"><span className="rounded bg-[#f1ebe1] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#7a5a2e]">Draft</span><span className="truncate text-[14px]">{x.title}</span></span>
                      <span className="shrink-0 text-[11px] text-black/40">{timeAgo(x.updated_at)}</span>
                    </Link>
                  ))}
                  {d.tenders.map((t: any) => (
                    <Link key={t.id} href={`/tender/view?id=${t.id}`} className="flex items-center justify-between gap-3 py-2.5 no-underline">
                      <span className="flex min-w-0 items-center gap-2"><span className="rounded bg-[#e8eef5] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[var(--blue)]">{t.pdf_available ? "PDF" : "Tender"}</span><span className="truncate text-[14px]">{t.title}</span></span>
                      <span className="shrink-0 text-[11px] text-black/40">{t.standards?.length || 0} std · {timeAgo(t.created_at)}</span>
                    </Link>
                  ))}
                  {d.analyses.map((a: any) => (
                    <Link key={a.id} href={`/analyze?id=${a.id}`} className="flex items-center justify-between gap-3 py-2.5 no-underline">
                      <span className="flex min-w-0 items-center gap-2"><span className="rounded bg-[#f7e4e2] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[var(--red)]">Review</span><span className="truncate text-[14px]">{a.filename}</span></span>
                      <span className="shrink-0 text-[11px] text-black/40">{a.summary?.total_mentioned ?? 0} refs · {timeAgo(a.created_at)}</span>
                    </Link>
                  ))}
                </div>
              )}
            </Panel>
            <Panel title="Recent activity" action={<Link href="/activity" className="text-[13px] text-[var(--blue)] no-underline hover:underline">View all →</Link>}>
              {d.activity.length === 0 ? <Empty title="Nothing yet" /> : <ActivityList items={d.activity.slice(0, 8)} />}
            </Panel>
          </div>
          <div className="min-w-0 space-y-5">
            <Panel title={`Tender basket · ${basket.items.length}`} action={basket.items.length ? <Link href="/tender/create" className="text-[13px] text-[var(--blue)] no-underline hover:underline">Build →</Link> : null}>
              {basket.items.length === 0 ? <p className="text-[13px] text-black/50">No standards selected yet.</p> : (
                <div className="space-y-2">{basket.items.slice(0, 6).map((x) => (
                  <div key={x.is_number} className="flex items-center justify-between gap-2">
                    <Link href={standardHref(x.is_number)} className="mono truncate text-[13px] no-underline hover:underline">{x.is_number}</Link>
                    <TypeBadge type={x.type} label={x.type_label} size="xs" />
                  </div>))}
                  {basket.items.length > 6 && <button onClick={() => basket.setOpen(true)} className="text-xs text-[var(--blue)]">+{basket.items.length - 6} more</button>}
                </div>
              )}
            </Panel>
            <Panel title="Recent standards">
              {d.recent_standards.length === 0 ? <p className="text-[13px] text-black/50">Standards you open or select appear here.</p> : (
                <div className="space-y-2.5">{d.recent_standards.map((x: any) => (
                  <Link key={x.is_number} href={standardHref(x.is_number)} className="block no-underline">
                    <div className="flex items-center justify-between gap-2"><span className="mono text-[13px] font-semibold text-[var(--blue)]">{x.is_number}</span><IndexBadge indexed={x.indexed} /></div>
                    <div className="truncate text-[12px] text-black/55">{x.title}</div>
                  </Link>))}
                </div>
              )}
            </Panel>
            <Panel title="Recent searches">
              {d.searches.length === 0 ? <p className="text-[13px] text-black/50">No searches yet.</p> : (
                <div className="flex flex-wrap gap-1.5">{d.searches.map((s: any) => (
                  <Link key={s.id} href={s.kind === "search" ? `/search?q=${encodeURIComponent(s.query)}` : `/chat?q=${encodeURIComponent(s.query)}`}
                    className="max-w-full truncate rounded-full border border-[var(--line)] bg-white px-2.5 py-1 text-[12px] no-underline hover:border-black/30" title={s.query}>{s.query.slice(0, 48)}</Link>))}
                </div>
              )}
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Home() {
  const { user, ready } = useAuth();
  const [meta, setMeta] = useState<any>(null);
  useEffect(() => { api.metadata().then(setMeta).catch(() => {}); }, []);
  if (!ready) return <div className="min-h-screen bg-[#f4ead7]" />;
  return user ? <Dashboard meta={meta} /> : <StoryLanding />;
}
