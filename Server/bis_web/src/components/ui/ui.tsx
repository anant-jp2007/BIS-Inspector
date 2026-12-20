"use client";

import { useEffect, useState } from "react";

import Link from "next/link";
import { TYPE_ICON, typeMeta } from "@/lib/stdtypes";
import { Icon } from "@/components/ui/Icon";

export function PageHeader({ eyebrow, title, desc, actions }: { eyebrow?: string; title: string; desc?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4 border-b border-[var(--line)] pb-5">
      <div className="min-w-0">
        {eyebrow && <div className="label">{eyebrow}</div>}
        <h1 className="display-font mt-1.5 text-[32px] leading-tight tracking-[-0.02em]">{title}</h1>
        {desc && <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--muted)]">{desc}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function Spinner({ className = "" }: { className?: string }) {
  return <span className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent align-[-2px] ${className}`} aria-label="Loading" />;
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-black/[.06] ${className}`} />;
}

export function SkeletonCards({ n = 3 }: { n?: number }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: n }).map((_, i) => (
        <div key={i} className="card rounded-xl p-4">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="mt-3 h-3 w-3/4" />
          <Skeleton className="mt-2 h-3 w-1/2" />
        </div>
      ))}
    </div>
  );
}

export function Empty({ title, desc, action }: { title: string; desc?: string; action?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-black/15 bg-white/50 px-5 py-8 text-center">
      <div className="text-sm font-medium">{title}</div>
      {desc && <div className="mx-auto mt-1 max-w-md text-xs leading-5 text-[var(--muted)]">{desc}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start justify-between gap-3 rounded-xl border border-[#e6c3bf] bg-[#fbefed] px-4 py-3 text-sm text-[#7d2018]">
      <span>{message}</span>
      {onRetry && <button onClick={onRetry} className="shrink-0 text-xs font-medium underline">Retry</button>}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn"; children: React.ReactNode }) {
  const cls = tone === "warn" ? "border-[#ecd7b4] bg-[#fcf5e8] text-[#7a4b0a]" : "border-[#cfdbe7] bg-[#eef3f8] text-[#23405e]";
  return <div className={`rounded-xl border px-4 py-3 text-xs leading-5 ${cls}`}>{children}</div>;
}

export function TypeBadge({ type, label, size = "sm" }: { type?: string; label?: string; size?: "sm" | "xs" }) {
  const m = typeMeta(type);
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium ${size === "xs" ? "px-2 py-[1px] text-[10px]" : "px-2.5 py-0.5 text-[11px]"}`}
      style={{ color: m.color, background: m.bg }}>
      <Icon name={TYPE_ICON[(type as keyof typeof TYPE_ICON) || "general"] || "file-text"} size={size === "xs" ? 11 : 12} strokeWidth={2} />
      {label || m.label}
    </span>
  );
}

export function IndexBadge({ indexed }: { indexed: boolean }) {
  return indexed ? (
    <span className="whitespace-nowrap rounded-full border border-[#bfd8cb] bg-[#eef7f2] px-2 py-0.5 text-[10px] font-medium text-[#1f6b4a]" title="Full text is indexed: section and page evidence available">Full text indexed</span>
  ) : (
    <span className="whitespace-nowrap rounded-full border border-black/10 bg-black/[.03] px-2 py-0.5 text-[10px] font-medium text-black/55" title="Listed in the BIS catalogue; the detailed indexed document is not available yet">Catalogue only</span>
  );
}

export function Btn({ children, variant = "primary", className = "", ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger" }) {
  const base = "inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-45";
  const v = {
    primary: "bg-[var(--blue)] text-white hover:bg-[#223d5a]",
    secondary: "border border-[var(--line)] bg-white text-[var(--foreground)] hover:border-black/25",
    ghost: "text-[var(--muted)] hover:bg-black/[.04] hover:text-black",
    danger: "border border-[#e6c3bf] bg-white text-[var(--red)] hover:bg-[#fbefed]",
  }[variant];
  return <button className={`${base} ${v} ${className}`} {...rest}>{children}</button>;
}

export function LinkBtn({ href, children, variant = "primary", className = "" }: { href: string; children: React.ReactNode; variant?: "primary" | "secondary"; className?: string }) {
  const v = variant === "primary" ? "bg-[var(--blue)] text-white hover:bg-[#223d5a]" : "border border-[var(--line)] bg-white hover:border-black/25";
  return <Link href={href} className={`inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium no-underline transition ${v} ${className}`}>{children}</Link>;
}

export function timeAgo(iso?: string) {
  if (!iso) return "";
  const t = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z").getTime();
  const s = Math.max(1, Math.round((Date.now() - t) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(t).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** "Intelligence state": shows the retrieval pipeline stage by stage instead of a generic spinner. */
export function ProgressSteps({ steps, interval = 2200, done = false, compact = false }: { steps: string[]; interval?: number; done?: boolean; compact?: boolean }) {
  const [i, setI] = useStepTimer(steps.length, interval);
  void setI;
  const active = done ? steps.length : i;
  return (
    <ol className={`flex flex-col ${compact ? "gap-0.5" : "gap-1"} text-[13px]`} aria-live="polite">
      {steps.map((s, k) => (
        <li key={s} className="flex flex-col items-start">
          <span className={`flex items-center gap-2 ${k < active ? "text-[#1f6b4a]" : k === active ? "font-medium text-black" : "text-black/35"}`}>
            {k < active ? <Icon name="circle-check" size={15} /> : k === active ? <Spinner className="h-[14px] w-[14px] text-[var(--blue)]" /> : <span className="inline-block h-[15px] w-[15px] rounded-full border border-black/20" />}
            {s}{k === active ? "…" : ""}
          </span>
          {k < steps.length - 1 && !compact && <span className={`ml-[6px] h-3 w-px ${k < active ? "bg-[#1f6b4a]/50" : "bg-black/15"}`} />}
        </li>
      ))}
    </ol>
  );
}

function useStepTimer(n: number, interval: number): [number, (v: number) => void] {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, n - 1)), interval);
    return () => clearInterval(t);
  }, [n, interval]);
  return [i, setI];
}
