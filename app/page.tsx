"use client";
import { useEffect, useState } from "react";
import Link from "next/link";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const SECTIONS = [
  { href: "/search", label: "Search", desc: "Hybrid dense + keyword search across every clause and table." },
  { href: "/recommend", label: "Recommend", desc: "Describe a product or spec, get matching IS numbers." },
  { href: "/tender", label: "Tender", desc: "Upload a tender PDF and check it against the standards graph." },
  { href: "/graph", label: "Graph", desc: "Browse standards by department, committee, or classification." },
];

export default function Home() {
  const [health, setHealth] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API}/health`)
      .then((r) => r.json())
      .then(setHealth)
      .catch((e) => setErr(e.message));
  }, []);

  return (
    <div className="max-w-2xl">
      <header className="mb-10 border-b border-[#171A1C]/15 pb-6">
        <h1 className="font-serif text-3xl tracking-tight">BIS Standards</h1>
        <p className="mt-2 text-sm leading-relaxed text-[#171A1C]/65">
          Search, recommendation, and tender compliance checking against the
          Indian Standards graph.
        </p>
      </header>

      <nav className="mb-10 divide-y divide-[#171A1C]/10 border-y border-[#171A1C]/15">
        {SECTIONS.map((s) => (
          <Link
            key={s.href}
            href={s.href}
            className="group flex items-baseline justify-between py-4 hover:bg-[#171A1C]/[0.02]"
          >
            <div>
              <span className="text-sm font-medium">{s.label}</span>
              <span className="ml-3 text-xs text-[#171A1C]/50">{s.desc}</span>
            </div>
            <span className="text-[#171A1C]/30 transition-transform group-hover:translate-x-0.5">
              →
            </span>
          </Link>
        ))}
      </nav>

      <section>
        <h2 className="mb-3 text-sm font-medium">Backend status</h2>
        {err && (
          <p className="border-l-2 border-[#A6291F] pl-3 text-sm text-[#A6291F]">
            {err}
          </p>
        )}
        {!health && !err && <p className="text-sm text-[#171A1C]/45">Checking…</p>}
        {health && (
          <ul className="space-y-1.5 text-sm">
            {Object.entries(health.services).map(([k, v]: any) => (
              <li key={k} className="flex items-center gap-2 font-mono text-xs">
                <span className={v.ok ? "text-[#2E6B4F]" : "text-[#A6291F]"}>●</span>
                <span>{k}</span>
                <span className="text-[#171A1C]/40">
                  {v.ok ? "connected" : "unreachable"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}