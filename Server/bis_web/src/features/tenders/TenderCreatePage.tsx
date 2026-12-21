"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import type { BasketItem } from "@/lib/types";
import { normalizeIs, standardHref } from "@/lib/is";
import { TYPE_ORDER } from "@/lib/stdtypes";
import { useAuth, useBasket } from "@/components/layout/providers";
import { ErrorBox, IndexBadge, Notice, PageHeader, ProgressSteps, Spinner, TypeBadge } from "@/components/ui/ui";
import { useTitle } from "@/lib/useTitle";

type Form = {
  title: string; organization: string; buyer: string; reference_no: string; quantity: string;
  delivery_location: string; delivery_period: string; requirements: string; testing: string;
  inspection: string; certification: string; warranty: string;
};
const EMPTY: Form = { title: "", organization: "", buyer: "", reference_no: "", quantity: "", delivery_location: "", delivery_period: "", requirements: "", testing: "", inspection: "", certification: "", warranty: "" };

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return <label className="block"><span className="field-label">{label}{hint && <span className="ml-1 font-normal text-black/40">{hint}</span>}</span>{children}</label>;
}

function Step({ n, title, desc, children }: { n: number; title: string; desc?: string; children: React.ReactNode }) {
  return (
    <section className="card rounded-2xl p-6">
      <div className="mb-4 flex items-start gap-3">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--blue)] text-[13px] font-semibold text-white">{n}</span>
        <div><h2 className="text-[16px] font-semibold">{title}</h2>{desc && <p className="text-[13px] text-black/55">{desc}</p>}</div>
      </div>
      {children}
    </section>
  );
}

function suggestTesting(items: BasketItem[]) {
  const tests = items.filter((x) => x.type === "test_method" || x.type === "sampling");
  if (!tests.length) return "";
  return "Type tests and acceptance tests shall be carried out as per:\n" + tests.map((x) => `- ${x.is_number} — ${x.title}`).join("\n");
}

function BuilderInner() {
  const params = useSearchParams();
  const router = useRouter();
  const { user, ready } = useAuth();
  const basket = useBasket();
  const [form, setForm] = useState<Form>(EMPTY);
  const [standards, setStandards] = useState<BasketItem[]>([]);
  const [draftId, setDraftId] = useState<string | null>(params.get("draft"));
  const [loaded, setLoaded] = useState(false);
  const [saveState, setSaveState] = useState<"" | "saving" | "saved">("");
  const [addIs, setAddIs] = useState("");
  const [addMsg, setAddMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const [dirty, setDirty] = useState(false); // a draft is only created once the user edits something
  const [titleError, setTitleError] = useState("");
  useTitle("Build tender");

  // Initial load: an existing draft, otherwise the tender basket (no per-standard API calls).
  useEffect(() => {
    if (!ready || loaded) return;
    const d = params.get("draft");
    if (d && user) {
      api.draft(d).then((doc) => { setForm({ ...EMPTY, ...(doc.data?.form || {}) }); setStandards(doc.data?.standards || []); setDraftId(d); })
        .catch(() => setStandards(basket.items)).finally(() => setLoaded(true));
    } else {
      setStandards(basket.items);
      setForm((f) => ({ ...f, testing: f.testing || suggestTesting(basket.items) }));
      setLoaded(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, user]);

  // Keep the builder in sync when the basket changes (e.g. added from the drawer).
  const basketKey = basket.items.map((x) => x.is_number).join("|");
  useEffect(() => {
    if (!loaded || params.get("draft")) return;
    setStandards((prev) => {
      const keep = prev.filter((p) => basket.has(p.is_number));
      const added = basket.items.filter((b) => !keep.some((k) => k.is_number === b.is_number));
      return [...keep, ...added];
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [basketKey, loaded]);

  // Autosave the draft for signed-in users.
  useEffect(() => {
    if (!user || !loaded || (!dirty && !draftId)) return;
    if (!form.title && !form.requirements && !standards.length) return;
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(async () => {
      const id = draftId || Math.random().toString(16).slice(2, 14);
      setSaveState("saving");
      try {
        await api.saveDraft(id, { form, standards }, form.title || "Untitled tender draft");
        if (!draftId) { setDraftId(id); router.replace(`/tender/create?draft=${id}`, { scroll: false }); }
        setSaveState("saved");
      } catch { setSaveState(""); }
    }, 1200);
    return () => { if (saveTimer.current) clearTimeout(saveTimer.current); };
  }, [form, standards, user, loaded, draftId, router, dirty]);

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    setDirty(true);
    if (k === "title") setTitleError("");
    setForm({ ...form, [k]: e.target.value });
  };
  const editions = useMemo(() => {
    const byBase = new Map<string, BasketItem[]>();
    standards.forEach((x) => { const b = x.is_number.replace(/:\d{4}$/, ""); byBase.set(b, [...(byBase.get(b) || []), x]); });
    return Array.from(byBase.values()).filter((v) => v.length > 1);
  }, [standards]);
  const keepLatest = () => {
    setDirty(true);
    const drop = new Set(editions.flatMap((v) => [...v].sort((a, b) => b.is_number.localeCompare(a.is_number)).slice(1).map((x) => x.is_number)));
    setStandards(standards.filter((x) => !drop.has(x.is_number)));
    if (!params.get("draft")) drop.forEach((is) => basket.remove(is));
  };
  const sorted = useMemo(() => [...standards].sort((a, b) => TYPE_ORDER.indexOf(a.type) - TYPE_ORDER.indexOf(b.type)), [standards]);
  const hasSpec = standards.some((x) => x.type === "specification");
  const hasTest = standards.some((x) => x.type === "test_method" || x.type === "sampling");

  const removeStd = (is: string) => { setDirty(true); setStandards(standards.filter((x) => x.is_number !== is)); if (!params.get("draft")) basket.remove(is); };
  const addByNumber = async () => {
    if (!addIs.trim()) return;
    setAddMsg("");
    try {
      const r = await api.resolve(addIs);
      if (!r.found) { setAddMsg(`${r.normalized} is not in the catalogue.`); return; }
      if (standards.some((x) => x.is_number === r.is_number)) { setAddMsg(`${r.is_number} is already included.`); return; }
      const s = await api.search(r.is_number, { limit: 1 });
      const rec = s.standards.find((x) => x.is_number === r.is_number) || { is_number: r.is_number, title: "", type: "general", type_label: "General", indexed: r.indexed };
      const item: BasketItem = { is_number: rec.is_number, title: rec.title, type: rec.type, type_label: rec.type_label, indexed: rec.indexed };
      setDirty(true);
      setStandards([...standards, item]);
      if (!params.get("draft")) basket.add(item);
      setAddIs(""); setAddMsg(r.exact_edition ? "" : `Added latest catalogue edition ${r.is_number}.`);
    } catch (e: any) { setAddMsg(e.message); }
  };

  const generate = async () => {
    if (!form.title.trim()) { setTitleError("Enter a tender title."); titleRef.current?.focus(); titleRef.current?.scrollIntoView({ block: "center" }); return; }
    if (!standards.length) { setError("Select at least one Indian Standard."); return; }
    setBusy(true); setError("");
    try {
      const res = await api.generateTender({ ...form, organization: form.organization || "Procurement Department", selected_standards: standards.map((x) => x.is_number), draft_id: draftId });
      router.push(`/tender/view?id=${res.tender_id}`);
    } catch (e: any) { setError(e.message); setBusy(false); }
  };

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="Tender builder" title="Build a tender specification"
        desc="Standards from your basket are already included. Fill in the procurement details, then generate the tender — LaTeX and PDF follow."
        actions={user ? <span className="text-xs text-black/45">{saveState === "saving" ? "Saving draft…" : saveState === "saved" ? "Draft saved" : ""}</span> : <span className="text-xs text-black/45"><Link href="/login">Sign in</Link> to save drafts</span>} />

      <div className="grid gap-5 lg:grid-cols-[1fr_360px]">
        <div className="space-y-5">
          <Step n={1} title="Procurement details">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2"><Field label="Tender title"><input ref={titleRef} value={form.title} onChange={set("title")} aria-invalid={!!titleError} aria-describedby="title-err" className={`field ${titleError ? "border-[var(--red)]" : ""}`} placeholder="e.g. Supply of LED street lighting luminaires" />{titleError && <span id="title-err" className="mt-1 block text-[12px] text-[var(--red)]">{titleError}</span>}</Field></div>
              <Field label="Organisation"><input value={form.organization} onChange={set("organization")} className="field" placeholder="e.g. Kota Municipal Corporation" /></Field>
              <Field label="Buyer / department" hint="(optional)"><input value={form.buyer} onChange={set("buyer")} className="field" /></Field>
              <Field label="Quantity"><input value={form.quantity} onChange={set("quantity")} className="field" placeholder="e.g. 500 nos." /></Field>
              <Field label="Tender reference" hint="(optional)"><input value={form.reference_no} onChange={set("reference_no")} className="field" /></Field>
              <Field label="Delivery location"><input value={form.delivery_location} onChange={set("delivery_location")} className="field" /></Field>
              <Field label="Delivery period"><input value={form.delivery_period} onChange={set("delivery_period")} className="field" placeholder="e.g. within 90 days of PO" /></Field>
            </div>
          </Step>
          <Step n={2} title="Technical requirements" desc="Plain language is fine; lines starting with “-” become bullet points.">
            <div className="grid gap-4">
              <Field label="Technical requirements"><textarea rows={5} value={form.requirements} onChange={set("requirements")} className="field" placeholder={"- Rated power 90 W, efficacy ≥ 110 lm/W\n- IP66 ingress protection"} /></Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Testing"><textarea rows={4} value={form.testing} onChange={set("testing")} className="field" placeholder="Type/acceptance tests and test standards" /></Field>
                <Field label="Inspection"><textarea rows={4} value={form.inspection} onChange={set("inspection")} className="field" placeholder="e.g. Pre-dispatch inspection by purchaser" /></Field>
                <Field label="Certification"><textarea rows={3} value={form.certification} onChange={set("certification")} className="field" placeholder="e.g. Valid BIS licence / CRS registration" /></Field>
                <Field label="Warranty"><textarea rows={3} value={form.warranty} onChange={set("warranty")} className="field" placeholder="e.g. 5 years from commissioning" /></Field>
              </div>
            </div>
          </Step>
        </div>

        <div className="space-y-5 lg:sticky lg:top-6 lg:self-start">
          <Step n={3} title={`Applicable standards · ${standards.length}`}>
            <div className="max-h-[42vh] space-y-2 overflow-y-auto pr-1">
              {sorted.length === 0 && <div className="rounded-lg border border-dashed border-black/15 p-4 text-[13px] text-black/55">No standards yet. <Link href="/chat">Ask the assistant</Link> or add an IS number below.</div>}
              {sorted.map((x) => (
                <div key={x.is_number} className="rounded-lg border border-[var(--line)] p-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <Link href={standardHref(x.is_number)} className="mono text-[12.5px] font-semibold text-[var(--blue)] no-underline">{x.is_number}</Link>
                    <button onClick={() => removeStd(x.is_number)} className="text-[11px] text-black/40 hover:text-[var(--red)]" aria-label={`Remove ${x.is_number}`}>Remove</button>
                  </div>
                  <div className="mt-0.5 line-clamp-2 text-[12px] leading-4 text-black/60">{x.title}</div>
                  <div className="mt-1.5 flex gap-1.5"><TypeBadge type={x.type} label={x.type_label} size="xs" /><IndexBadge indexed={x.indexed} /></div>
                </div>
              ))}
            </div>
            <div className="mt-3 flex gap-2">
              <input value={addIs} onChange={(e) => setAddIs(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addByNumber(); } }} placeholder="Add IS number…" className="field py-2 text-[13px]" aria-label="Add IS number" />
              <button onClick={addByNumber} className="rounded-lg border border-[var(--line)] bg-white px-3 text-sm">Add</button>
            </div>
            {addIs && <div className="mt-1 text-[11px] text-black/45">Will look up <span className="mono">{normalizeIs(addIs)}</span></div>}
            {addMsg && <div className="mt-1 text-[12px] text-black/60">{addMsg}</div>}
            {editions.length > 0 && (
              <div className="mt-3"><Notice tone="warn">
                More than one edition of {editions.map((v) => v[0].is_number.replace(/:\d{4}$/, "")).join(", ")} is included. Tenders should cite one edition.
                <button onClick={keepLatest} className="ml-1 font-semibold underline">Keep latest only</button>
              </Notice></div>
            )}
            {standards.length > 0 && (!hasSpec || !hasTest) && (
              <div className="mt-3"><Notice tone="warn">{!hasSpec ? "No product specification standard selected. " : ""}{!hasTest ? "No test method or sampling standard selected — acceptance testing may be unenforceable." : ""}</Notice></div>
            )}
          </Step>
          <div className="card rounded-2xl p-5">
            {error && <div className="mb-3"><ErrorBox message={error} /></div>}
            <button onClick={generate} disabled={busy || !standards.length} className="w-full rounded-xl bg-[var(--blue)] py-3 text-sm font-medium text-white disabled:opacity-40">
              {busy ? <span className="inline-flex items-center gap-2"><Spinner /> Drafting tender…</span> : "Generate tender →"}
            </button>
            {busy ? <div className="mt-4"><ProgressSteps steps={["Collecting selected standards", "Retrieving evidence clauses", "Drafting tender sections", "Preparing LaTeX document"]} interval={6000} /></div>
              : <p className="mt-2 text-center text-[11px] text-black/45">Drafted from your inputs and evidence retrieved from the selected standards.</p>}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function TenderCreatePage() {
  return <Suspense fallback={null}><BuilderInner /></Suspense>;
}
