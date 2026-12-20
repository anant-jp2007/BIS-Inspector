"use client";

import Link from "next/link";
import { standardHref } from "@/lib/is";
import { timeAgo } from "@/components/ui/ui";

const KIND: Record<string, { label: string; color: string }> = {
  chat: { label: "Chat", color: "#2b4c6f" }, recommend: { label: "Search", color: "#2b4c6f" },
  view_standard: { label: "Standard", color: "#1f6b5c" }, basket_add: { label: "Basket", color: "#6b4e9b" },
  basket_remove: { label: "Basket", color: "#8b9096" }, tender: { label: "Tender", color: "#9a5b0c" },
  pdf: { label: "PDF", color: "#9a5b0c" }, analysis: { label: "Analysis", color: "#a6291f" },
  draft: { label: "Draft", color: "#7a5a2e" }, auth: { label: "Account", color: "#8b9096" },
};

export function activityHref(a: any): string | null {
  if (!a.ref) return null;
  if (a.kind === "view_standard" || a.kind.startsWith("basket")) return standardHref(a.ref);
  if (a.kind === "chat") return `/chat?session=${a.ref}`;
  if (a.kind === "tender" || a.kind === "pdf") return `/tender/view?id=${a.ref}`;
  if (a.kind === "analysis") return `/analyze?id=${a.ref}`;
  if (a.kind === "draft") return `/tender/create?draft=${a.ref}`;
  return null;
}

export function ActivityList({ items }: { items: any[] }) {
  return (
    <ol className="relative border-l border-[var(--line)] pl-5">
      {items.map((a) => {
        const k = KIND[a.kind] || { label: a.kind, color: "#8b9096" };
        const href = activityHref(a);
        return (
          <li key={a.id} className="relative mb-3.5">
            <span className="absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-[var(--background)]" style={{ background: k.color }} />
            <div className="flex flex-wrap items-baseline gap-x-2 text-[13px]">
              <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: k.color }}>{k.label}</span>
              {href ? <Link href={href} className="no-underline hover:underline">{a.label}</Link> : <span>{a.label}</span>}
              <span className="text-[11px] text-black/40">{timeAgo(a.created_at)}</span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

