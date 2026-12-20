"use client";

import Link from "next/link";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useBasket } from "@/components/layout/providers";
import { IndexBadge, TypeBadge } from "@/components/ui/ui";
import { standardHref } from "@/lib/is";
import { TYPE_ORDER } from "@/lib/stdtypes";

export default function BasketDrawer() {
  const b = useBasket();
  const router = useRouter();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && b.setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [b]);
  if (!b.open) return null;
  const sorted = [...b.items].sort((x, y) => TYPE_ORDER.indexOf(x.type) - TYPE_ORDER.indexOf(y.type));
  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Tender basket">
      <div className="absolute inset-0 bg-black/25" onClick={() => b.setOpen(false)} />
      <aside className="absolute inset-y-0 right-0 flex w-full max-w-[420px] flex-col bg-[var(--background)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--line)] px-5 py-4">
          <div>
            <div className="label">Tender basket</div>
            <div className="display-font text-xl">{b.items.length} standard{b.items.length === 1 ? "" : "s"}</div>
          </div>
          <button onClick={() => b.setOpen(false)} className="rounded-lg px-2 py-1 text-sm text-black/55 hover:bg-black/5" aria-label="Close">Close</button>
        </div>
        <div className="flex-1 space-y-2 overflow-y-auto p-4">
          {sorted.length === 0 && (
            <div className="rounded-xl border border-dashed border-black/15 p-6 text-center text-sm text-black/55">
              Select standards from the assistant, search or a standard page. They collect here for the tender.
            </div>
          )}
          {sorted.map((x) => (
            <div key={x.is_number} className="card rounded-xl p-3">
              <div className="flex items-start justify-between gap-2">
                <Link href={standardHref(x.is_number)} onClick={() => b.setOpen(false)} className="mono text-[13px] font-semibold text-[var(--blue)] no-underline hover:underline">{x.is_number}</Link>
                <button onClick={() => b.remove(x.is_number)} className="text-xs text-black/45 hover:text-[var(--red)]" aria-label={`Remove ${x.is_number}`}>Remove</button>
              </div>
              <div className="mt-1 line-clamp-2 text-[13px] leading-5 text-black/70">{x.title}</div>
              <div className="mt-2 flex flex-wrap gap-1.5"><TypeBadge type={x.type} label={x.type_label} size="xs" /><IndexBadge indexed={x.indexed} /></div>
            </div>
          ))}
        </div>
        <div className="border-t border-[var(--line)] p-4">
          <button disabled={!b.items.length} onClick={() => { b.setOpen(false); router.push("/tender/create"); }}
            className="w-full rounded-xl bg-[var(--blue)] px-4 py-3 text-sm font-medium text-white disabled:opacity-40">Build tender with {b.items.length} standard{b.items.length === 1 ? "" : "s"} →</button>
          {b.items.length > 0 && <button onClick={b.clear} className="mt-2 w-full text-xs text-black/45 hover:text-black">Clear basket</button>}
        </div>
      </aside>
    </div>
  );
}
