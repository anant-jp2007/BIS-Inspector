"use client";
import { useState } from "react";
import Link from "next/link";
import { recommend } from "@/lib/api";

export default function RecommendPage() {
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  async function go() {
    if (!text.trim()) return;
    setLoading(true);
    setErr(null);
    setRes(null);
    try {
      setRes(await recommend(text, 5));
    } catch (e: any) {
      setErr(e.message);
    }
    setLoading(false);
  }

  return (
    <div className="max-w-2xl">
      <header className="mb-8 border-b border-[#171A1C]/15 pb-6">
        <h1 className="font-serif text-3xl tracking-tight">Recommend standards</h1>
        <p className="mt-2 text-sm text-[#171A1C]/65">
          Describe your product, technical spec, or tender clause.
        </p>
      </header>

      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={6}
        placeholder="e.g. Sulphate resisting Portland cement for marine construction"
        className="w-full border border-[#171A1C]/25 bg-white p-3 text-sm focus:border-[#2B4C6F] focus:outline-none"
      />

      <button
        onClick={go}
        disabled={loading || !text.trim()}
        className="mt-4 bg-[#2B4C6F] px-5 py-2.5 text-sm text-white disabled:opacity-40"
      >
        {loading ? "Analyzing…" : "Get recommendations"}
      </button>

      {err && (
        <p className="mt-4 border-l-2 border-[#A6291F] pl-3 text-sm text-[#A6291F]">{err}</p>
      )}
      {res?.warning && (
        <p className="mt-4 border-l-2 border-[#B5690E] pl-3 text-xs text-[#B5690E]">
          {res.warning}
        </p>
      )}

      <div className="mt-8 space-y-3">
        {res?.recommendations?.map((r: any, i: number) => (
          <div key={i} className="border border-[#171A1C]/15 px-4 py-3">
            <div className="flex items-center justify-between">
              <Link
                href={`/standards/${encodeURIComponent(r.is_number)}`}
                className="font-mono text-sm text-[#2B4C6F] underline decoration-[#2B4C6F]/30 underline-offset-2"
              >
                {r.is_number}
              </Link>
              <span className="font-mono text-xs text-[#171A1C]/50">
                confidence {r.confidence}
              </span>
            </div>
            {r.title && <div className="mt-1.5 text-sm font-medium">{r.title}</div>}
            {r.reason && <p className="mt-1.5 text-sm text-[#171A1C]/65">{r.reason}</p>}
            {r.matched_section && (
              <p className="mt-2 text-xs text-[#171A1C]/40">Matched: {r.matched_section}</p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}