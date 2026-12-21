"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import type { ChatMsg } from "@/lib/types";
import { useAuth, useBasket } from "@/components/layout/providers";
import Markdown from "@/components/ui/Markdown";
import { RecommendationGroups } from "@/components/standards/StandardCard";
import { ErrorBox, IndexBadge, ProgressSteps, Spinner, TypeBadge, timeAgo } from "@/components/ui/ui";
import { standardHref } from "@/lib/is";
import { useTitle } from "@/lib/useTitle";

const LANGS: [string, string][] = [
  ["auto", "Auto (match question)"], ["en", "English"], ["hi", "हिन्दी"], ["bn", "বাংলা"], ["ta", "தமிழ்"], ["te", "తెలుగు"], ["mr", "मराठी"],
  ["gu", "ગુજરાતી"], ["kn", "ಕನ್ನಡ"], ["ml", "മലയാളം"], ["pa", "ਪੰਜਾਬੀ"], ["or", "ଓଡ଼ିଆ"],
];

const SUGGESTIONS = [
  "Find the relevant standards for LED road and street lighting.",
  "Standards for Haridra (turmeric) rhizome used in traditional medicine",
  "Which standards apply to Portland pozzolana cement for a building contract?",
  "IS 456:2000 — what does it cover and which test standards go with it?",
  "सड़क निर्माण के लिए कंक्रीट के परीक्षण के कौन से मानक लागू होते हैं?",
];

const STEPS = ["Finding relevant standards", "Checking catalogue", "Following standard references", "Retrieving evidence", "Preparing recommendation"];

function Thinking() {
  return <ProgressSteps steps={STEPS} interval={2600} />;
}

function AssistantMessage({ m }: { m: ChatMsg }) {
  const [showSources, setShowSources] = useState(false);
  return (
    <div className="space-y-4">
      <div className="card rounded-2xl rounded-tl-md px-5 py-4 shadow-[0_1px_2px_rgba(0,0,0,.03)]">
        <Markdown>{m.content}</Markdown>
        {m.warning && <div className="mt-3 text-[11px] text-[#8a560b]">{m.warning}</div>}
        {!!m.citations?.length && (
          <div className="mt-3 border-t border-[var(--line)] pt-2.5">
            <button onClick={() => setShowSources((v) => !v)} className="text-[12px] text-black/55 hover:text-black">
              {showSources ? "Hide" : "Show"} {m.citations.length} source excerpt{m.citations.length === 1 ? "" : "s"}
            </button>
            {showSources && (
              <ul className="mt-2 space-y-1.5">
                {m.citations.map((c, i) => (
                  <li key={i} className="text-[12px] leading-5 text-black/60">
                    <Link href={standardHref(c.standard_id || "")} className="mono font-medium text-[var(--blue)] no-underline hover:underline">{c.standard_id}</Link>
                    {" · "}{c.section}{c.pages?.length ? ` · p. ${c.pages.join(", ")}` : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      {!!m.notices?.length && (
        <div className="space-y-2">
          {m.notices.map((n) => (
            <div key={n.is_number} className="flex flex-wrap items-center gap-2 rounded-xl border border-black/10 bg-white/70 px-4 py-2.5 text-[12.5px]">
              <span className="mono font-semibold">{n.is_number}</span>
              {n.status === "catalogue_only" ? <IndexBadge indexed={false} /> : <span className="rounded-full bg-[#fbefed] px-2 py-0.5 text-[10px] font-medium text-[var(--red)]">Not in catalogue</span>}
              <span className="text-black/60">{n.title ? `${n.title} — ` : ""}{n.message}</span>
            </div>
          ))}
        </div>
      )}
      {!!m.recommendations?.length && (
        <div>
          <div className="label mb-2">Recommended standards · select to add to the tender basket</div>
          <RecommendationGroups recs={m.recommendations} />
        </div>
      )}
    </div>
  );
}

function ChatInner() {
  useTitle("AI Assistant");
  const params = useSearchParams();
  const router = useRouter();
  const { user, ready } = useAuth();
  const basket = useBasket();
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [language, setLanguage] = useState("auto");
  const [showHistory, setShowHistory] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<any[]>([]);
  const [loadingSession, setLoadingSession] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const autoSent = useRef(false);

  const [langReady, setLangReady] = useState(false);
  useEffect(() => { try { const l = localStorage.getItem("bis_lang"); if (l) setLanguage(l); } catch {} setLangReady(true); }, []);
  useEffect(() => { if (langReady) try { localStorage.setItem("bis_lang", language); } catch {} }, [language, langReady]);

  const refreshSessions = useCallback(() => { if (user) api.chats().then(setSessions).catch(() => {}); }, [user]);
  useEffect(() => { refreshSessions(); }, [refreshSessions]);

  const sessionParam = params.get("session");
  useEffect(() => {
    if (!ready || !sessionParam || !user || sessionParam === sessionId) return;
    setLoadingSession(true);
    api.chatSession(sessionParam)
      .then((r) => { setSessionId(sessionParam); setMessages(r.messages.map((m: any) => ({ ...m }))); })
      .catch((e) => setError(e.message))
      .finally(() => setLoadingSession(false));
  }, [sessionParam, ready, user, sessionId]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages.length, busy]);

  const send = useCallback(async (text: string) => {
    const content = text.trim();
    if (!content || busy) return;
    setError("");
    const next: ChatMsg[] = [...messages, { role: "user", content }];
    setMessages([...next, { role: "assistant", content: "", pending: true }]);
    setInput("");
    setBusy(true);
    try {
      const res = await api.chat(next.map((m) => ({ role: m.role, content: m.content })), basket.items.map((x) => x.is_number), language, sessionId);
      setMessages([...next, { role: "assistant", content: res.answer, recommendations: res.recommendations, citations: res.citations, notices: res.notices, warning: res.warning }]);
      if (res.session_id && res.session_id !== sessionId) {
        setSessionId(res.session_id);
        router.replace(`/chat?session=${res.session_id}`, { scroll: false });
        refreshSessions();
      }
    } catch (e: any) {
      setMessages(next);
      setError(e.message || "The assistant could not respond.");
    } finally {
      setBusy(false);
    }
  }, [messages, busy, basket.items, language, sessionId, router, refreshSessions]);

  const q = params.get("q");
  useEffect(() => {
    if (q && !autoSent.current && ready && langReady) { autoSent.current = true; send(q); }
  }, [q, ready, langReady, send]);

  const newChat = () => { setMessages([]); setSessionId(null); setError(""); router.replace("/chat"); };

  return (
    <div className="-mb-10 flex h-[calc(100vh-64px)] gap-5 max-[960px]:h-auto max-[960px]:flex-col">
      {user && showHistory && (
        <aside className="flex w-[220px] shrink-0 flex-col max-[960px]:w-full">
          <button onClick={newChat} className="rounded-lg border border-[var(--line)] bg-white px-3 py-2 text-left text-sm font-medium hover:border-black/25">+ New chat</button>
          <div className="label mt-5 mb-2 px-1">Recent chats</div>
          <div className="flex-1 space-y-0.5 overflow-y-auto">
            {sessions.length === 0 && <div className="px-1 text-xs text-black/45">Your conversations are saved here.</div>}
            {sessions.map((s) => (
              <Link key={s.id} href={`/chat?session=${s.id}`} className={`block rounded-lg px-2.5 py-2 no-underline ${s.id === sessionId ? "bg-white ring-1 ring-black/[.06]" : "hover:bg-white/60"}`}>
                <div className="line-clamp-2 text-[13px] leading-snug">{s.title}</div>
                <div className="mt-0.5 text-[10.5px] text-black/40">{timeAgo(s.updated_at)}</div>
              </Link>
            ))}
          </div>
        </aside>
      )}

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] pb-3">
          <div>
            <div className="label">AI Assistant</div>
            <h1 className="display-font text-2xl tracking-tight">Procurement standards assistant</h1>
          </div>
          <div className="flex items-center gap-2">
            <label className="text-xs text-black/50" htmlFor="lang">Answer in</label>
            <select id="lang" value={language} onChange={(e) => setLanguage(e.target.value)} className="rounded-lg border border-[var(--line)] bg-white px-2.5 py-1.5 text-sm">
              {LANGS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            {user && <button onClick={() => setShowHistory((v) => !v)} aria-expanded={showHistory} className="rounded-lg border border-[var(--line)] bg-white px-2.5 py-1.5 text-sm hover:border-black/25">History{sessions.length ? ` · ${sessions.length}` : ""}</button>}
            {messages.length > 0 && <button onClick={newChat} className="rounded-lg border border-[var(--line)] bg-white px-2.5 py-1.5 text-sm hover:border-black/25">New chat</button>}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto py-5 pr-1">
          {loadingSession && <div className="flex items-center gap-2 text-sm text-black/50"><Spinner /> Loading conversation…</div>}
          {!loadingSession && messages.length === 0 && (
            <div className="mx-auto max-w-2xl pt-6">
              <p className="text-[15px] leading-7 text-black/65">
                Describe what you are procuring, paste a technical specification, or ask about an IS number. I will recommend Indian Standards with reasons and evidence, grouped by type — product specification, test methods, sampling, codes of practice — so you can build the tender.
              </p>
              <div className="mt-5 grid gap-2">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => send(s)} className="card rounded-xl px-4 py-3 text-left text-sm hover:border-[var(--blue)]/50">{s}</button>
                ))}
              </div>
              {!user && ready && <p className="mt-5 text-xs text-black/45"><Link href="/login" className="text-[var(--blue)]">Sign in</Link> to save conversations and tender drafts.</p>}
            </div>
          )}
          <div className="mx-auto max-w-[880px] space-y-6">
            {messages.map((m, i) =>
              m.role === "user" ? (
                <div key={i} className="flex justify-end">
                  <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-md bg-[var(--blue)] px-4 py-2.5 text-[14px] leading-6 text-white">{m.content}</div>
                </div>
              ) : m.pending ? (
                <div key={i} className="card rounded-2xl rounded-tl-md px-5 py-4"><Thinking /></div>
              ) : (
                <AssistantMessage key={i} m={m} />
              ))}
            {error && <ErrorBox message={error} onRetry={() => { const last = [...messages].reverse().find((m) => m.role === "user"); if (last) { setMessages(messages.slice(0, messages.lastIndexOf(last))); send(last.content); } }} />}
            <div ref={endRef} />
          </div>
        </div>

        <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="border-t border-[var(--line)] pt-3">
          <div className="mx-auto flex max-w-[880px] items-end gap-2 rounded-2xl border border-[var(--line)] bg-white p-2 focus-within:border-[var(--blue)]">
            <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2} disabled={busy}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }}
              placeholder="Describe the requirement or ask about a standard… (Shift+Enter for a new line)"
              aria-label="Message" className="max-h-40 min-h-[44px] flex-1 resize-none bg-transparent px-2 py-1.5 text-[14px] outline-none" />
            <button type="submit" disabled={busy || !input.trim()} className="rounded-xl bg-[var(--blue)] px-4 py-2.5 text-sm font-medium text-white disabled:opacity-40">{busy ? <Spinner /> : "Send"}</button>
          </div>
        </form>
      </section>

      <aside className="w-[260px] shrink-0 max-[1399px]:hidden">
        <div className="card sticky top-0 rounded-2xl p-4">
          <div className="label">Tender basket</div>
          <div className="mt-0.5 text-lg font-semibold">{basket.items.length} selected</div>
          <div className="mt-3 max-h-[46vh] space-y-2 overflow-y-auto">
            {basket.items.length === 0 && <div className="rounded-lg border border-dashed border-black/15 p-3 text-xs leading-5 text-black/50">Use “Add to tender” on a recommendation. Selections appear here instantly.</div>}
            {basket.items.map((x) => (
              <div key={x.is_number} className="rounded-lg border border-[var(--line)] p-2.5">
                <div className="flex items-start justify-between gap-2">
                  <span className="mono text-[12px] font-semibold">{x.is_number}</span>
                  <button onClick={() => basket.remove(x.is_number)} className="text-[11px] text-black/40 hover:text-[var(--red)]" aria-label={`Remove ${x.is_number}`}>✕</button>
                </div>
                <div className="mt-0.5 line-clamp-2 text-[11.5px] leading-4 text-black/60">{x.title}</div>
                <div className="mt-1.5"><TypeBadge type={x.type} label={x.type_label} size="xs" /></div>
              </div>
            ))}
          </div>
          <Link href="/tender/create" aria-disabled={!basket.items.length}
            className={`mt-4 block rounded-xl px-4 py-2.5 text-center text-sm font-medium no-underline ${basket.items.length ? "bg-[var(--blue)] text-white" : "pointer-events-none bg-black/[.05] text-black/35"}`}>
            Build tender →
          </Link>
        </div>
      </aside>
    </div>
  );
}

export default function ChatPage() {
  return <Suspense fallback={<div className="flex items-center gap-2 text-sm text-black/50"><Spinner /> Loading…</div>}><ChatInner /></Suspense>;
}
