"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/components/layout/providers";
import { Empty, ErrorBox, LinkBtn, PageHeader, SkeletonCards, timeAgo } from "@/components/ui/ui";

export default function TendersPage() {
  const { user, ready } = useAuth();
  const [data, setData] = useState<{ tenders: any[]; analyses: any[]; drafts: any[] } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!user) return;
    Promise.all([api.tenders("generated"), api.tenders("analysis"), api.drafts()])
      .then(([tenders, analyses, drafts]) => setData({ tenders, analyses, drafts: drafts.filter((d) => d.status !== "generated") }))
      .catch((e) => setError(e.message));
  }, [user]);

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader eyebrow="Tenders" title="My tenders" desc="Generated tender specifications, drafts in progress and tender reviews."
        actions={<><LinkBtn href="/tender/create">New tender</LinkBtn><LinkBtn href="/analyze" variant="secondary">Analyze a PDF</LinkBtn></>} />
      {ready && !user ? <Empty title="Sign in to keep your tenders" desc="Tenders you generate while signed in are saved and listed here." action={<LinkBtn href="/login">Sign in</LinkBtn>} />
        : error ? <ErrorBox message={error} /> : !data ? <SkeletonCards n={3} /> : (
        <div className="space-y-8">
          {data.drafts.length > 0 && (
            <section><h2 className="label mb-3">Drafts in progress</h2>
              <div className="grid gap-3 md:grid-cols-2">{data.drafts.map((d) => (
                <div key={d.id} className="card flex items-start justify-between gap-3 rounded-xl p-4 hover:border-black/25">
                  <Link href={`/tender/create?draft=${d.id}`} className="min-w-0 flex-1 no-underline">
                    <div className="truncate font-medium">{d.title === "Untitled tender draft" && d.data?.standards?.length ? `Draft · ${d.data.standards.slice(0, 2).map((x: any) => x.is_number.replace(/:\d{4}$/, "")).join(", ")}${d.data.standards.length > 2 ? ` +${d.data.standards.length - 2}` : ""}` : d.title}</div>
                    <div className="mt-1 text-xs text-black/50">{d.data?.standards?.length || 0} standards · edited {timeAgo(d.updated_at)}</div>
                  </Link>
                  <button onClick={async () => { await api.deleteDraft(d.id); setData((x) => x && { ...x, drafts: x.drafts.filter((y) => y.id !== d.id) }); }}
                    className="shrink-0 rounded-md px-2 py-1 text-xs text-black/50 hover:bg-[#fbefed] hover:text-[var(--red)]" aria-label={`Delete draft ${d.title}`}>Delete</button>
                </div>))}</div>
            </section>
          )}
          <section><h2 className="label mb-3">Generated tenders</h2>
            {data.tenders.length === 0 ? <Empty title="No generated tenders yet" desc="Select standards in the assistant and use Build tender." /> : (
              <div className="card divide-y divide-[var(--line)] rounded-2xl">{data.tenders.map((t) => (
                <Link key={t.id} href={`/tender/view?id=${t.id}`} className="flex items-center justify-between gap-4 px-5 py-3.5 no-underline hover:bg-black/[.015]">
                  <div className="min-w-0"><div className="truncate font-medium">{t.title}</div><div className="text-xs text-black/45">{t.organization} · {t.standards?.length || 0} standards</div></div>
                  <div className="flex shrink-0 items-center gap-3 text-xs text-black/45">{t.pdf_available && <span className="rounded bg-[#eef7f2] px-1.5 py-0.5 font-medium text-[#1f6b4a]">PDF ready</span>}{timeAgo(t.created_at)}</div>
                </Link>))}</div>
            )}
          </section>
          <section><h2 className="label mb-3">Tender reviews</h2>
            {data.analyses.length === 0 ? <Empty title="No tender reviews yet" desc="Upload an existing tender PDF to check its standard references." /> : (
              <div className="card divide-y divide-[var(--line)] rounded-2xl">{data.analyses.map((a) => (
                <Link key={a.id} href={`/analyze?id=${a.id}`} className="flex items-center justify-between gap-4 px-5 py-3.5 no-underline hover:bg-black/[.015]">
                  <div className="min-w-0"><div className="truncate font-medium">{a.filename}</div><div className="text-xs text-black/45">{a.summary?.total_mentioned} references · {a.summary?.missing_count} suggested additions · {a.summary?.ambiguities} ambiguities</div></div>
                  <span className="shrink-0 text-xs text-black/45">{timeAgo(a.created_at)}</span>
                </Link>))}</div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
