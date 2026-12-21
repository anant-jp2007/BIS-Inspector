"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth, useBasket } from "@/components/layout/providers";
import { Icon } from "@/components/ui/Icon";

const GROUPS: { title: string; links: { href: string; label: string; icon: string }[] }[] = [
  { title: "Workspace", links: [
    { href: "/", label: "Dashboard", icon: "layout-dashboard" },
    { href: "/chat", label: "AI Assistant", icon: "message-square-text" },
    { href: "/search", label: "Search standards", icon: "search" },
    { href: "/graph", label: "Standards graph", icon: "network" },
  ]},
  { title: "Tenders", links: [
    { href: "/tender/create", label: "Build tender", icon: "file-plus-2" },
    { href: "/analyze", label: "Analyze tender", icon: "file-search" },
    { href: "/tender", label: "My tenders", icon: "folder-open" },
    { href: "/activity", label: "Activity", icon: "activity" },
  ]},
];

export default function Nav() {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const { user, logout, ready } = useAuth();
  const basket = useBasket();
  const [mobileOpen, setMobileOpen] = useState(false);
  useEffect(() => setMobileOpen(false), [pathname]);

  const isActive = (href: string) =>
    href === "/" ? pathname === "/" : href === "/tender" ? pathname === "/tender" || pathname.startsWith("/tender/view") : pathname.startsWith(href);

  const content = (
    <div className="flex h-full flex-col">
      <Link href="/" className="flex items-center gap-3 px-2 no-underline">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--blue)] text-white"><Icon name="scan-search" size={20} strokeWidth={2} /></div>
        <div className="leading-tight">
          <div className="text-[14px] font-semibold tracking-tight">BIS Inspector</div>
          <div className="text-[10px] uppercase tracking-[.16em] text-black/45">BIS standards · procurement</div>
        </div>
      </Link>

      <button onClick={() => basket.setOpen(true)} aria-label={`Open tender basket (${basket.items.length} selected)`}
        className="mt-6 flex items-center justify-between rounded-xl border border-[var(--line)] bg-white px-3 py-2.5 text-left transition hover:border-black/25">
        <span>
          <span className="block text-[11px] uppercase tracking-[.12em] text-black/45">Tender basket</span>
          <span className="block text-sm font-medium">{basket.items.length} standard{basket.items.length === 1 ? "" : "s"} selected</span>
        </span>
        <Icon name="shopping-basket" size={18} className="mr-1 text-black/45" />
        <span className={`flex h-7 min-w-7 items-center justify-center rounded-full px-2 text-xs font-semibold ${basket.items.length ? "bg-[var(--blue)] text-white" : "bg-black/[.06] text-black/50"}`}>{basket.items.length}</span>
      </button>

      <nav className="mt-6 space-y-6" aria-label="Main">
        {GROUPS.map((g) => (
          <div key={g.title}>
            <div className="label mb-1.5 px-2 text-[10px]">{g.title}</div>
            <div className="space-y-0.5">
              {g.links.map((l) => {
                const active = isActive(l.href);
                return (
                  <Link key={l.href} href={l.href} aria-current={active ? "page" : undefined}
                    className={`flex items-center gap-3 rounded-lg px-2.5 py-2 text-[14px] no-underline transition ${active ? "bg-white font-medium text-[var(--blue)] shadow-[0_1px_2px_rgba(0,0,0,.06)] ring-1 ring-black/[.06]" : "text-black/65 hover:bg-white/70 hover:text-black"}`}>
                    <Icon name={l.icon} size={17} />
                    {l.label}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="mt-auto border-t border-[var(--line)] pt-4">
        {!ready ? null : user ? (
          <div className="flex items-center justify-between gap-2 px-1">
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#e3e8ee] text-xs font-semibold text-[var(--blue)]">
                {(user.name || user.email).slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0 leading-tight">
                <div className="truncate text-sm font-medium">{user.name}</div>
                <div className="truncate text-[11px] text-black/45">{user.organization || user.email}</div>
              </div>
            </div>
            <button onClick={async () => { await logout(); router.push("/login"); }} className="rounded-md px-2 py-1 text-xs text-black/55 hover:bg-black/5 hover:text-black">Sign out</button>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2">
            <Link href="/login" className="rounded-lg border border-[var(--line)] bg-white px-3 py-2 text-center text-sm no-underline hover:border-black/25">Sign in</Link>
            <Link href="/signup" className="rounded-lg bg-[var(--blue)] px-3 py-2 text-center text-sm text-white no-underline">Sign up</Link>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[var(--sidebar)] border-r border-[var(--line)] bg-[#f1f1ec] px-4 py-5 min-[961px]:block">
        {content}
      </aside>
      <div className="fixed inset-x-0 top-0 z-30 flex h-14 items-center justify-between border-b border-[var(--line)] bg-[#f1f1ec]/95 px-4 backdrop-blur min-[961px]:hidden">
        <Link href="/" className="flex items-center gap-2 no-underline">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--blue)] text-white"><Icon name="scan-search" size={18} strokeWidth={2} /></div>
          <span className="text-sm font-semibold">BIS Inspector</span>
        </Link>
        <div className="flex items-center gap-2">
          <button onClick={() => basket.setOpen(true)} className="rounded-lg border border-[var(--line)] bg-white px-2.5 py-1.5 text-xs">Basket · {basket.items.length}</button>
          <button onClick={() => setMobileOpen(true)} aria-label="Open menu" className="rounded-lg border border-[var(--line)] bg-white px-2.5 py-1.5 text-xs">Menu</button>
        </div>
      </div>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 min-[961px]:hidden">
          <div className="absolute inset-0 bg-black/30" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-[280px] bg-[#f1f1ec] px-4 py-5 shadow-xl">{content}</aside>
        </div>
      )}
    </>
  );
}
