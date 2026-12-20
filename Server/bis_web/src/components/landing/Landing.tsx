"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { Icon } from "@/components/ui/Icon";
import { ChapterBadge, INK, Note, Reveal, SEPIA, SketchArrow, SketchBox } from "./sketch";
import { CableCoil, ControlGear, Foundation, Laptop, Luminaire, PoleSection, TenderPages } from "./art";

/* ---------- layout helpers ---------- */
const PAPER_BG = {
  backgroundColor: "#f4ead7",
  backgroundImage:
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 .45 0 0 0 0 .38 0 0 0 0 .28 0 0 0 .09 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\"), radial-gradient(ellipse at 20% 0%, rgba(255,250,238,.9), transparent 60%)",
};

/** Fixed-aspect drawing stage: children are placed in design pixels, scaled responsively. */
function Stage({ w, h, children, className = "" }: { w: number; h: number; children: React.ReactNode; className?: string }) {
  return <div className={`relative w-full ${className}`} style={{ aspectRatio: `${w} / ${h}`, containerType: "inline-size" }}>{children}</div>;
}
function Place({ x, y, w, children, className = "", style }: { x: number; y: number; w?: number; children: React.ReactNode; className?: string; style?: React.CSSProperties }) {
  return <div className={`absolute ${className}`} style={{ left: `calc(${x} * var(--u))`, top: `calc(${y} * var(--u))`, width: w ? `calc(${w} * var(--u))` : undefined, ...style }}>{children}</div>;
}
/** Sets --u so 1 design px scales with the stage width. */
function Scaled({ w, h, children, className = "" }: { w: number; h: number; children: React.ReactNode; className?: string }) {
  return (
    <Stage w={w} h={h} className={className}>
      <div className="absolute inset-0" style={{ ["--u" as string]: `calc(100cqw / ${w})` }}>{children}</div>
    </Stage>
  );
}
function Arrow({ w, h, d, dashed, delay, color }: { w: number; h: number; d: string; dashed?: boolean; delay?: number; color?: string }) {
  return <SketchArrow viewBox={`0 0 ${w} ${h}`} d={d} dashed={dashed} delay={delay} color={color} className="absolute inset-0 h-full w-full" />;
}

const TAG: Record<string, { c: string; bg: string; icon: string }> = {
  "Product specification": { c: "#2b4c6f", bg: "#e6ecf2", icon: "clipboard-list" },
  "Test method": { c: "#1f6b5c", bg: "#e1efe9", icon: "flask-conical" },
  Safety: { c: "#9a3b2f", bg: "#f6e3dd", icon: "hard-hat" },
  "Code of practice": { c: "#8a5a14", bg: "#f5e8d2", icon: "scroll-text" },
  Component: { c: "#6b5b3f", bg: "#efe6d6", icon: "package" },
};
function Tag({ t }: { t: keyof typeof TAG }) {
  const m = TAG[t];
  return <span className="inline-flex items-center gap-1 rounded-full px-2 py-[2px] text-[10.5px] font-medium" style={{ color: m.c, background: m.bg }}><Icon name={m.icon} size={11} strokeWidth={2} />{t}</span>;
}

function StdCard({ is, title, tag, children, seed = 3, tilt = 0 }: { is: string; title: string; tag: keyof typeof TAG; children?: React.ReactNode; seed?: number; tilt?: number }) {
  return (
    <SketchBox seed={seed} tilt={tilt} className="p-3.5">
      <div className="mono text-[13px] font-bold" style={{ color: INK }}>{is}</div>
      <div className="mt-0.5 text-[12px] leading-[1.35] text-[#4a453c]">{title}</div>
      {children && <div className="my-2 flex justify-center">{children}</div>}
      <div className="mt-2"><Tag t={tag} /></div>
    </SketchBox>
  );
}

function Chapter({ n, id, title, text, children, aside, last = false }: { n: number; id?: string; title: React.ReactNode; text: React.ReactNode; children: React.ReactNode; aside?: React.ReactNode; last?: boolean }) {
  return (
    <section id={id} className="relative mx-auto max-w-[1200px] px-5 py-14 md:px-8 md:py-20">
      <div className="grid grid-cols-[minmax(0,1fr)] items-center gap-10 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
        <Reveal>
          <div className="flex min-w-0 items-start gap-4">
            <div className="relative shrink-0">
              <ChapterBadge n={n} />
              {!last && (
                <svg className="pointer-events-none absolute left-1/2 top-[54px] hidden h-[240px] w-[60px] -translate-x-1/2 md:block" viewBox="0 0 60 240" aria-hidden>
                  <defs><linearGradient id={`jl${n}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#6f675b" stopOpacity=".7" /><stop offset="1" stopColor="#6f675b" stopOpacity="0" /></linearGradient></defs>
                  <path d={n % 2 ? "M30,0 C8,40 52,80 30,120 C10,158 46,196 28,240" : "M30,0 C52,42 8,84 30,124 C50,160 14,200 32,240"} fill="none" stroke={`url(#jl${n})`} strokeWidth="1.2" strokeDasharray="4 5" />
                </svg>
              )}
            </div>
            <div className="min-w-0">
              <h2 className="display-font text-[30px] leading-[1.1] tracking-[-0.01em] text-[#1d1b17] md:text-[34px]">{title}</h2>
              <div className="mt-3 text-[15px] leading-7 text-[#4a453c]">{text}</div>
            </div>
          </div>
          {aside && <div className="mt-4">{aside}</div>}
        </Reveal>
        <Reveal delay={120}>{children}</Reveal>
      </div>
    </section>
  );
}

/* ---------- page ---------- */
export default function Landing() {
  const router = useRouter();
  const [meta, setMeta] = useState<any>(null);
  const [q, setQ] = useState("");
  useEffect(() => { api.metadata().then(setMeta).catch(() => {}); }, []);
  const fmt = (n?: number, fb = "—") => (typeof n === "number" ? n.toLocaleString("en-IN") : fb);

  return (
    <div className="relative min-h-screen overflow-x-clip text-[#1d1b17]" style={PAPER_BG}>
      {/* ------------------------------------------------ nav */}
      <header className="sticky top-0 z-40 border-b border-[#1d1b17]/10 bg-[#f4ead7]/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between px-5 md:px-8">
          <Link href="/welcome" className="flex items-center gap-2.5 no-underline">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#1f3a33] text-[#f5ecdb]"><Icon name="scan-search" size={20} strokeWidth={2} /></span>
            <span className="leading-tight">
              <span className="display-font block text-[18px]">BIS Inspector</span>
              <span className="block text-[9.5px] uppercase tracking-[.18em] text-[#1d1b17]/55">Standards-backed procurement</span>
            </span>
          </Link>
          <nav className="hidden items-center gap-7 text-[14px] md:flex" aria-label="Landing">
            <a href="#story" className="no-underline hover:underline">How it works</a>
            <a href="#features" className="no-underline hover:underline">Features</a>
            <a href="#inspect" className="no-underline hover:underline">Tender check</a>
            <a href="#tech" className="no-underline hover:underline">Technology</a>
          </nav>
          <div className="flex items-center gap-2">
            <Link href="/login" className="rounded-lg px-3 py-2 text-[14px] no-underline hover:bg-black/5 max-sm:hidden">Sign in</Link>
            <Link href="/signup" className="inline-flex items-center gap-1.5 rounded-lg bg-[#1f3a33] px-4 py-2 text-[14px] font-medium text-[#f5ecdb] no-underline hover:bg-[#162b25]">Get started <Icon name="arrow-right" size={15} /></Link>
          </div>
        </div>
      </header>

      {/* ------------------------------------------------ hero */}
      <section className="relative mx-auto grid max-w-[1320px] items-center gap-6 px-5 pt-10 md:px-8 lg:grid-cols-[minmax(0,0.78fr)_minmax(0,1.22fr)] lg:pt-6">
        <Reveal className="relative z-10">
          <h1 className="display-font text-[44px] leading-[1.02] tracking-[-0.02em] md:text-[58px]">
            From Products<br />to Procurement,
            <span className="mt-2 block text-[26px] leading-tight tracking-normal md:text-[32px]">powered by Indian Standards.</span>
          </h1>
          <p className="mt-6 text-[16px] font-medium">Understand. Explore. Select. Build tenders.</p>
          <p className="mt-2 max-w-[460px] text-[15px] leading-7 text-[#4a453c]">
            AI search, a knowledge graph of the BIS catalogue and explainable recommendations — so every tender cites the right standard, the right edition and the right tests.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link href="/search" className="inline-flex items-center gap-2 rounded-lg bg-[#1f3a33] px-5 py-3 text-[15px] font-medium text-[#f5ecdb] no-underline hover:bg-[#162b25]">Explore the platform <Icon name="arrow-right" size={16} /></Link>
            <a href="#story" className="inline-flex items-center gap-2 rounded-lg border border-[#1d1b17]/20 bg-[#fbf6ea] px-5 py-3 text-[15px] no-underline hover:border-[#1d1b17]/40">
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#1d1b17] text-[#f5ecdb]"><svg width="9" height="10" viewBox="0 0 9 10"><path d="M1 1 L8 5 L1 9 Z" fill="currentColor" /></svg></span>
              See how it works
            </a>
          </div>
        </Reveal>
        <div className="relative lg:-mr-10">
          <Scaled w={800} h={500}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/landing/hero-lamp-scene.webp" alt="Pencil sketch of an LED street light in front of a heritage government building" className="absolute inset-0 h-full w-full object-contain" />
            <Place x={392} y={16}><span className="text-[calc(12*var(--u))] font-semibold tracking-[.12em] text-[#3a352d]">LED LUMINAIRE</span></Place>
            <Place x={392} y={212}><span className="text-[calc(12*var(--u))] font-semibold tracking-[.12em] text-[#3a352d]">POLE</span></Place>
            <Place x={392} y={452}><span className="text-[calc(12*var(--u))] font-semibold tracking-[.12em] text-[#3a352d]">FOUNDATION</span></Place>
            <Arrow w={800} h={500} d="M430,30 C448,40 452,58 452,72" delay={300} color={INK} />
            <Arrow w={800} h={500} d="M424,226 C406,230 392,236 380,240" delay={500} color={INK} />
            <Arrow w={800} h={500} d="M404,450 C398,440 392,432 386,426" delay={700} color={INK} />
            <Place x={92} y={70} w={230}><Note className="!text-[calc(21*var(--u))]" rotate={-6}>Every product follows Indian Standards.</Note></Place>
            <Arrow w={800} h={500} d="M300,86 C340,70 380,70 420,84" delay={900} />
            <Place x={60} y={250} w={250}><Note className="!text-[calc(18*var(--u))]" rotate={-4}>A single product can be governed by multiple standards — by scope, component and usage.</Note></Place>
            <Arrow w={800} h={500} d="M300,300 C330,296 346,290 358,284" delay={1100} />
          </Scaled>
        </div>
      </section>

      {/* ------------------------------------------------ stats */}
      <section className="relative z-10 mx-auto max-w-[1200px] px-5 md:px-8">
        <Reveal>
          <SketchBox seed={11} className="px-2 py-4">
            <div className="grid grid-cols-2 gap-y-4 md:grid-cols-5">
              {[
                { icon: "book-marked", big: fmt(meta?.standards, "24,000+"), small: "Indian Standards in the catalogue" },
                { icon: "file-check-2", big: fmt(meta?.indexed_standards, "567"), small: "with full text & clause evidence" },
                { icon: "users", big: fmt(meta?.committees, "394"), small: "technical committees" },
                { icon: "landmark", big: fmt(meta?.departments, "17"), small: "BIS departments" },
                { icon: "network", big: "1,42,000+", small: "standard-to-standard references" },
              ].map((s, i) => (
                <div key={s.small} className={`flex items-center gap-3 px-4 ${i ? "md:border-l md:border-dashed md:border-[#1d1b17]/15" : ""}`}>
                  <Icon name={s.icon} size={26} strokeWidth={1.4} className="text-[#3a352d]" />
                  <div className="leading-tight"><div className="display-font text-[22px]">{s.big}</div><div className="text-[12px] text-[#4a453c]">{s.small}</div></div>
                </div>
              ))}
            </div>
          </SketchBox>
        </Reveal>
      </section>

      <div id="story" />
      {/* ------------------------------------------------ 1 */}
      <Chapter n={1} title={<>Every product has<br />a story in Indian Standards</>}
        text={<>Take an LED street light. It isn&apos;t one product — it&apos;s a luminaire, a driver, a pole, wiring and a foundation. Each part is covered by its own Indian Standard.</>}>
        <div className="hidden md:block">
          <Scaled w={720} h={360}>
            <Place x={-10} y={70} w={230}><Luminaire className="w-full" /></Place>
            <Place x={190} y={150} w={175}><ControlGear className="w-full" /></Place>
            <Place x={352} y={10} w={120}><PoleSection className="w-full" /></Place>
            <Place x={455} y={160} w={165}><CableCoil className="w-full" /></Place>
            <Place x={590} y={150} w={150}><Foundation className="w-full" /></Place>
            {[
              [10, 44, "LED LUMINAIRE", "IS 10322 (Part 5/Sec 3)"], [205, 118, "CONTROL GEAR (DRIVER)", "IS 15885 (Part 2/Sec 13)"],
              [385, 222, "POLE", "IS 1332"], [480, 290, "WIRING", "IS 694 · IS 732"], [610, 322, "FOUNDATION", "IS 456"],
            ].map(([x, y, a, b]) => (
              <Place key={a as string} x={x as number} y={y as number}>
                <div className="text-[calc(10.5*var(--u))] font-semibold tracking-[.1em] text-[#3a352d]">{a}</div>
                <div className="mono text-[calc(10.5*var(--u))] text-[#9b6a3f]">{b}</div>
              </Place>
            ))}
            <Place x={520} y={0} w={200}><Note className="!text-[calc(19*var(--u))]" rotate={-4}>Different components.<br />Different standards.<br />One complete solution.</Note></Place>
          </Scaled>
        </div>
        <div className="grid grid-cols-2 gap-3 md:hidden">
          {[["LED luminaire", "IS 10322 (Part 5/Sec 3)"], ["Driver", "IS 15885 (Part 2/Sec 13)"], ["Pole", "IS 1332"], ["Wiring", "IS 694 · IS 732"], ["Foundation", "IS 456"]].map(([a, b]) => (
            <SketchBox key={a} className="p-3"><div className="text-[13px] font-semibold">{a}</div><div className="mono text-[12px] text-[#9b6a3f]">{b}</div></SketchBox>
          ))}
        </div>
      </Chapter>

      {/* ------------------------------------------------ 2 */}
      <div className="relative">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/landing/trees-left.webp" alt="" aria-hidden className="pointer-events-none absolute -left-10 top-0 hidden w-[330px] opacity-90 xl:block" />
        <Chapter n={2} id="features" title={<>Multiple standards<br />for one product</>}
          text={<>Each component is covered from a different angle — <b>product specification</b>, <b>safety</b>, <b>test methods</b>, <b>codes of practice</b>. BIS Inspector tags every standard by type, so nothing is missed.</>}>
          <div className="hidden md:block">
            <Scaled w={720} h={500}>
              <Place x={250} y={0} w={230}><StdCard is="IS 10322 (Part 5/Sec 3):2026" title="Luminaires for road and street lighting" tag="Product specification" seed={5}><Luminaire className="h-16" /></StdCard></Place>
              <Place x={0} y={180} w={210}><StdCard is="IS 1332:1986" title="Precast reinforced concrete street-lighting poles" tag="Component" seed={7} tilt={-1}><PoleSection className="h-20" /></StdCard></Place>
              <Place x={262} y={250} w={210}><StdCard is="IS 15885 (Part 2/Sec 13):2012" title="Electronic control gear for LED modules" tag="Safety" seed={9}><ControlGear className="h-16" /></StdCard></Place>
              <Place x={510} y={150} w={210}><StdCard is="IS 13383 (Part 2):1992" title="Photometry of road & street-lighting luminaires" tag="Test method" seed={13} tilt={1}>
                <svg viewBox="0 0 80 60" className="h-16"><rect x="14" y="6" width="52" height="48" rx="3" fill="none" stroke="#3a352d" strokeWidth="1.4" />{[16, 26, 36, 46].map((y) => <g key={y}><path d={`M20,${y} l3,3 l6,-6`} fill="none" stroke="#1f6b5c" strokeWidth="1.5" /><path d={`M34,${y} L58,${y}`} stroke="#3a352d" strokeWidth="1" opacity=".6" /></g>)}</svg>
              </StdCard></Place>
              <Arrow w={720} h={500} d="M250,70 C160,70 110,110 108,176" delay={200} />
              <Arrow w={720} h={500} d="M480,70 C570,70 610,100 614,146" delay={400} />
              <Arrow w={720} h={500} d="M214,300 C236,306 246,310 258,314" delay={600} />
              <Arrow w={720} h={500} d="M476,300 C490,290 498,280 506,266" delay={800} />
              <Place x={520} y={400} w={200}><Note className="!text-[calc(19*var(--u))]" rotate={-5}>Different standards cover different aspects of the same product.</Note></Place>
            </Scaled>
          </div>
          <div className="grid gap-3 md:hidden">
            <StdCard is="IS 10322 (Part 5/Sec 3):2026" title="Luminaires for road and street lighting" tag="Product specification" />
            <StdCard is="IS 15885 (Part 2/Sec 13):2012" title="Electronic control gear for LED modules" tag="Safety" />
            <StdCard is="IS 13383 (Part 2):1992" title="Photometry of road & street-lighting luminaires" tag="Test method" />
          </div>
        </Chapter>
      </div>

      {/* ------------------------------------------------ 3 */}
      <div className="relative">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/landing/trees-right.webp" alt="" aria-hidden className="pointer-events-none absolute -right-10 -top-10 hidden w-[320px] opacity-90 xl:block" />
        <Chapter n={3} title={<>Standards are<br />connected</>}
          text={<>Standards cite each other for tests, safety and installation. Our knowledge graph maps these links from the BIS catalogue — so recommending one standard brings the ones it depends on.</>}>
          <div className="hidden md:block">
            <Scaled w={720} h={420}>
              <Place x={215} y={20} w={300}><SketchBox seed={21} className="px-4 py-3 text-center"><div className="mono whitespace-nowrap text-[15px] font-bold">IS 10322 (Part 5/Sec 3):2012</div><div className="text-[12.5px] text-[#4a453c]">Road & street-lighting luminaires</div></SketchBox></Place>
              <Place x={0} y={170} w={220}><SketchBox seed={22} className="px-3.5 py-2.5"><div className="mono text-[13px] font-bold">IS 13383 (Part 2):1992</div><div className="text-[12px] text-[#4a453c]">Photometry — method of measurement</div><div className="mt-1.5"><Tag t="Test method" /></div></SketchBox></Place>
              <Place x={500} y={170} w={220}><SketchBox seed={23} className="px-3.5 py-2.5"><div className="mono text-[13px] font-bold">IS 15885 (Part 2/Sec 1):2011</div><div className="text-[12px] text-[#4a453c]">Safety of lamp control gear</div><div className="mt-1.5"><Tag t="Safety" /></div></SketchBox></Place>
              <Place x={70} y={320} w={220}><SketchBox seed={24} className="px-3.5 py-2.5"><div className="mono text-[13px] font-bold">IS 732:2019</div><div className="text-[12px] text-[#4a453c]">Electrical wiring installations</div><div className="mt-1.5"><Tag t="Code of practice" /></div></SketchBox></Place>
              <Place x={440} y={320} w={230}><SketchBox seed={25} className="px-3.5 py-2.5"><div className="mono text-[13px] font-bold">SP 30:2023</div><div className="text-[12px] text-[#4a453c]">National Electrical Code of India</div></SketchBox></Place>
              <Arrow w={720} h={420} d="M270,80 C200,100 150,130 120,166" delay={200} />
              <Arrow w={720} h={420} d="M460,80 C530,100 580,130 600,166" delay={400} />
              <Arrow w={720} h={420} d="M340,86 C320,180 250,260 200,316" delay={600} />
              <Arrow w={720} h={420} d="M520,318 C480,240 430,160 400,90" delay={800} dashed />
              <Place x={188} y={100}><Note className="!text-[calc(17*var(--u))]" rotate={-8}>cites (tests)</Note></Place>
              <Place x={520} y={98}><Note className="!text-[calc(17*var(--u))]" rotate={6}>cites (safety)</Note></Place>
              <Place x={262} y={228}><Note className="!text-[calc(17*var(--u))]" rotate={-4}>cites (installation)</Note></Place>
              <Place x={462} y={226}><Note className="!text-[calc(17*var(--u))]" rotate={4}>cited by</Note></Place>
              <Place x={500} y={0} w={220}><Note className="!text-[calc(17*var(--u))] !text-[#9b6a3f]" rotate={3}>newer edition (2026) exists — we flag it</Note></Place>
            </Scaled>
          </div>
          <p className="md:hidden text-[14px] text-[#4a453c]">IS 10322 (Part 5/Sec 3) cites IS 13383 (Part 2) for photometry tests, IS 15885 for control-gear safety and IS 732 for wiring — and is itself cited by SP 30, the National Electrical Code.</p>
        </Chapter>
      </div>

      {/* ------------------------------------------------ 4 */}
      <Chapter n={4} title={<>We resolve overlap<br />and recommend</>}
        text={<>When several standards apply, the assistant reads their scope, compares them with your requirement and recommends the right ones — each with a <b>match score</b>, the <b>reason</b>, and the <b>clause & page</b> it came from.</>}>
        <div className="grid items-center gap-5 md:grid-cols-[minmax(0,1fr)_230px]">
          <Laptop className="aspect-[520/360] w-full">
            <div className="h-full bg-[#fdfaf2] px-[3%] py-[2.5%] text-[#1d1b17]">
              <div className="flex items-center justify-between text-[11px] font-semibold"><span>Recommended standards · 3</span><span className="rounded bg-[#e1efe9] px-1.5 text-[#1f6b5c]">LED street lighting</span></div>
              {[
                ["IS 10322 (Part 5/Sec 3):2026", "Luminaires for road & street lighting", 97, "Product specification", true],
                ["IS 16107 (Part 2/Sec 2):2017", "LED street-lighting luminaire performance", 91, "Product specification", true],
                ["IS 13383 (Part 2):1992", "Photometry — method of measurement", 88, "Test method", false],
              ].map(([is, t, m, tag, added]) => (
                <div key={is as string} className="mt-[2%] rounded-md border border-[#1d1b17]/15 bg-white px-2 py-1">
                  <div className="flex items-center justify-between"><span className="mono text-[10.5px] font-bold">{is}</span><span className="rounded bg-[#e1efe9] px-1 text-[9.5px] font-semibold text-[#1f6b5c]">Match {m}%</span></div>
                  <div className="text-[10px] text-[#4a453c]">{t}</div>
                  <div className="mt-1 flex items-center gap-1.5"><Tag t={tag as keyof typeof TAG} />{added ? <span className="inline-flex items-center gap-0.5 rounded bg-[#1f3a33] px-1.5 text-[9.5px] text-white"><Icon name="circle-check" size={10} />Added to tender</span> : null}</div>
                </div>
              ))}
            </div>
          </Laptop>
          <div className="relative">
            <Note className="mb-2 ml-2" rotate={-4}>Clear reasoning for each recommendation.</Note>
            <SketchBox seed={31} tilt={1.5} className="p-4">
              <div className="flex items-center gap-2 text-[14px] font-semibold"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#9b6a3f] text-white"><Icon name="scan-search" size={13} /></span>Why these standards?</div>
              <ul className="mt-3 space-y-2 text-[12.5px] leading-snug text-[#3a352d]">
                {["Directly covers road & street-lighting luminaires", "Performance and photometry tests are included", "CRS registration is compulsory for the luminaire and its LED driver"].map((x) => (
                  <li key={x} className="flex gap-2"><Icon name="circle-check" size={15} className="mt-[1px] text-[#1f6b5c]" />{x}</li>
                ))}
              </ul>
              <div className="mt-3 text-[11px] text-[#6b655a]">§ Scope · p. 1 — evidence shown for indexed standards</div>
            </SketchBox>
          </div>
        </div>
      </Chapter>

      {/* ------------------------------------------------ 5 */}
      <div className="relative">
        <Chapter n={5} title={<>Explore every standard<br />in depth</>}
          text={<>Open any standard for its sections, the standards it cites and is cited by, a side-by-side <b>compare</b>, its relationship <b>graph</b>, <b>edition history</b>, and <b>BIS certification</b> from the official compulsory-certification lists.</>}
          // eslint-disable-next-line @next/next/no-img-element
          aside={<img src="/landing/standards-books.webp" alt="" aria-hidden className="pointer-events-none -ml-6 hidden w-[380px] max-w-full lg:block" />}>
          <div className="relative">
            <SketchBox seed={41} className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="mono text-[16px] font-bold">IS 10322 (Part 5/Sec 3):2012</div>
                <span className="rounded-full bg-[#f5e8d2] px-2 py-0.5 text-[11px] font-medium text-[#8a5a14]">Later edition: 2026</span>
              </div>
              <div className="mt-2 flex flex-wrap gap-4 border-b border-[#1d1b17]/15 text-[12px] text-[#6b655a]">
                {["Overview", "Sections", "Allied standards", "Compare", "Graph", "Compliance"].map((t) => <span key={t} className={`pb-1.5 ${t === "Allied standards" ? "border-b-2 border-[#1f3a33] font-semibold text-[#1d1b17]" : ""}`}>{t}</span>)}
              </div>
              <div className="mt-3 grid gap-4 sm:grid-cols-[minmax(0,1fr)_200px]">
                <div className="space-y-1.5 text-[12.5px]">
                  <div className="text-[10.5px] font-semibold uppercase tracking-[.12em] text-[#6b655a]">Cites</div>
                  {[["IS 13383 (Part 2):1992", "Test method"], ["IS 15885 (Part 2/Sec 1):2011", "Safety"], ["IS 732:2019", "Code of practice"]].map(([a, t]) => (
                    <div key={a} className="flex items-center justify-between gap-2 rounded border border-[#1d1b17]/10 bg-white/70 px-2 py-1"><span className="mono">{a}</span><Tag t={t as keyof typeof TAG} /></div>
                  ))}
                  <div className="pt-1 text-[10.5px] font-semibold uppercase tracking-[.12em] text-[#6b655a]">Cited by</div>
                  <div className="rounded border border-[#1d1b17]/10 bg-white/70 px-2 py-1"><span className="mono">SP 30:2023</span> <span className="text-[#6b655a]">National Electrical Code</span></div>
                  <div className="flex items-center gap-1.5 pt-1 text-[12px] text-[#8a5a14]"><Icon name="badge-check" size={14} />CRS registration compulsory (Scheme-II)</div>
                </div>
                <svg viewBox="0 0 200 170" className="w-full" aria-label="Mini relationship graph">
                  {[[30, 30], [170, 30], [30, 140], [170, 140]].map(([x, y], i) => <path key={i} d={`M100,85 L${x},${y}`} stroke={i === 3 ? SEPIA : "#3a352d"} strokeWidth="1.2" strokeDasharray={i === 3 ? "4 3" : undefined} />)}
                  <rect x="58" y="72" width="84" height="26" rx="5" fill="#1f3a33" /><text x="100" y="89" textAnchor="middle" fontSize="10" fill="#fff" fontFamily="Consolas, monospace">IS 10322</text>
                  {[[30, 30, "IS 13383", "#1f6b5c"], [170, 30, "IS 15885", "#9a3b2f"], [30, 140, "IS 732", "#8a5a14"], [170, 140, "SP 30", "#3a352d"]].map(([x, y, l, c]) => (
                    <g key={l as string}><rect x={(x as number) - 30} y={(y as number) - 11} width="60" height="22" rx="4" fill="#fffaf0" stroke={c as string} /><text x={x as number} y={(y as number) + 4} textAnchor="middle" fontSize="9.5" fill="#1d1b17" fontFamily="Consolas, monospace">{l}</text></g>
                  ))}
                </svg>
              </div>
            </SketchBox>
            <Note className="absolute -right-2 -top-10 hidden md:block" rotate={4}>Visualise how standards connect.</Note>
          </div>
        </Chapter>

      </div>

      {/* ------------------------------------------------ 6 */}
      <Chapter n={6} title={<>Build tenders<br />faster</>}
        text={<>Selected standards flow straight into the tender builder. Add your quantity, delivery and technical requirements — the assistant drafts the specification with the right testing, inspection and certification clauses.</>}>
        <div className="grid items-center gap-6 sm:grid-cols-[minmax(0,1fr)_220px]">
          <SketchBox seed={51} className="p-5">
            <div className="text-[15px] font-semibold">Tender generator</div>
            <ul className="mt-3 space-y-2.5 text-[13.5px]">
              {["Add selected standards (grouped by type)", "Auto-draft technical requirements", "Testing, inspection & certification clauses", "Warnings for missing test methods or duplicate editions", "Edit the LaTeX, export a print-ready PDF"].map((x) => (
                <li key={x} className="flex items-center gap-2.5"><span className="flex h-[18px] w-[18px] items-center justify-center rounded-[4px] bg-[#1f3a33] text-white"><Icon name="circle-check" size={12} strokeWidth={2.4} /></span>{x}</li>
              ))}
            </ul>
          </SketchBox>
          <div className="relative">
            <TenderPages className="w-full" />
            <Note className="-mt-2 text-center" rotate={-3}>From standards to a ready-to-use tender document.</Note>
          </div>
        </div>
      </Chapter>

      {/* ------------------------------------------------ 7 */}
      <Chapter n={7} id="inspect" title={<>Inspect the tenders<br />you already have</>}
        text={<>Upload an existing tender PDF. BIS Inspector finds every IS reference, flags outdated or withdrawn editions and fake numbers, and builds a <b>coverage matrix</b> — requirement, standard, evidence, status.</>}>
        <SketchBox seed={61} className="overflow-x-auto p-4">
          <div className="mb-2 flex items-center justify-between text-[13px]"><span className="font-semibold">Coverage matrix — sample PWD tender</span><span className="text-[11px] text-[#6b655a]">sample_tender_pwd_kota.pdf</span></div>
          <table className="w-full min-w-[520px] text-[12.5px]">
            <thead><tr className="text-left text-[10.5px] uppercase tracking-[.1em] text-[#6b655a]"><th className="py-1.5">Requirement</th><th>Standard</th><th>Evidence</th><th>Status</th></tr></thead>
            <tbody>
              {[
                ["Product specification", "IS 1489 (Part 1)", "§ 7 Physical requirements", "ok", "Covered"],
                ["Sampling", "—", "—", "bad", "Missing → IS 2430"],
                ["Testing", "—", "“as required”", "warn", "Vague"],
                ["Design / code", "IS 456:2000", "cited (1978 → 2000)", "warn", "Outdated edition"],
                ["Certification", "—", "—", "bad", "Compulsory, not required"],
                ["Warranty", "—", "“defects, if any”", "warn", "Vague"],
              ].map(([a, b, c, s, l]) => (
                <tr key={a} className="border-t border-dashed border-[#1d1b17]/15">
                  <td className="py-1.5 font-medium">{a}</td><td className="mono">{b}</td><td className="text-[#4a453c]">{c}</td>
                  <td><span className={`inline-flex items-center gap-1 font-semibold ${s === "ok" ? "text-[#1f6b5c]" : s === "warn" ? "text-[#9a6412]" : "text-[#9a3b2f]"}`}><Icon name={s === "ok" ? "circle-check" : s === "warn" ? "triangle-alert" : "circle-x"} size={14} />{l}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
          <Note className="mt-2 text-right" rotate={-2}>Catches what a busy reviewer misses.</Note>
        </SketchBox>
      </Chapter>

      {/* ------------------------------------------------ 8 */}
      <Chapter n={8} id="tech" title={<>Powered by hybrid<br />retrieval</>}
        text={<>Semantic vectors and keyword BM25 over the actual PDF text in <b>Qdrant</b>, catalogue relationships in <b>Memgraph</b>, and an LLM that must cite what it retrieved — grounded answers with sources.</>}>
        <div className="flex flex-wrap items-center justify-center gap-3 md:flex-nowrap">
          <SketchBox seed={71} className="shrink-0 px-4 py-3 text-center"><div className="hand text-[22px]">Your query</div><div className="text-[11px] text-[#6b655a]">text · IS number · any language</div></SketchBox>
          <Icon name="arrow-right" size={22} className="text-[#9b6a3f] max-md:rotate-90" />
          <SketchBox seed={72} className="p-3">
            <div className="mb-2 text-center text-[11px] font-semibold uppercase tracking-[.12em] text-[#6b655a]">Hybrid retrieval</div>
            <div className="flex gap-2">
              <div className="rounded-md border border-[#1d1b17]/15 bg-white/80 px-3 py-2 text-center"><Icon name="layers" size={22} className="mx-auto text-[#9a3b2f]" /><div className="mt-1 text-[13px] font-semibold">Qdrant</div><div className="text-[10.5px] text-[#6b655a]">bge-m3 + BM25<br />clause evidence</div></div>
              <div className="self-center text-[18px] text-[#6b655a]">+</div>
              <div className="rounded-md border border-[#1d1b17]/15 bg-white/80 px-3 py-2 text-center"><Icon name="network" size={22} className="mx-auto text-[#8a5a14]" /><div className="mt-1 text-[13px] font-semibold">Memgraph</div><div className="text-[10.5px] text-[#6b655a]">catalogue graph<br />related standards</div></div>
            </div>
          </SketchBox>
          <Icon name="arrow-right" size={22} className="text-[#9b6a3f] max-md:rotate-90" />
          <SketchBox seed={73} className="shrink-0 px-4 py-3 text-center"><Icon name="sparkles" size={22} className="mx-auto text-[#2b4c6f]" /><div className="mt-1 text-[13px] font-semibold">LLM + reasoning</div><div className="text-[10.5px] text-[#6b655a]">explainable answer<br />with sources</div></SketchBox>
        </div>
      </Chapter>

      {/* ------------------------------------------------ 9 */}
      <Chapter n={9} last title={<>Multilingual<br />by design</>}
        text={<>Ask in Hindi, Tamil, Telugu, Bengali or English. Answers, reasons and summaries come back in your language — IS numbers stay exact.</>}>
        <div>
          <div className="flex flex-wrap gap-2.5">
            {["English", "हिन्दी", "தமிழ்", "తెలుగు", "ಕನ್ನಡ", "বাংলা", "मराठी", "ગુજરાતી"].map((l, i) => (
              <SketchBox key={l} seed={80 + i} fill={i === 0 ? "rgba(214,232,220,.85)" : i === 1 ? "rgba(250,235,200,.9)" : "rgba(255,251,242,.85)"} className="px-4 py-2 text-[15px]">{l}</SketchBox>
            ))}
          </div>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <SketchBox seed={91} className="p-3 text-[13.5px]"><div className="text-[10.5px] uppercase tracking-[.12em] text-[#6b655a]">You ask</div>सड़क निर्माण के लिए कंक्रीट के परीक्षण के कौन से मानक लागू होते हैं?</SketchBox>
            <SketchBox seed={92} className="p-3 text-[13.5px]"><div className="text-[10.5px] uppercase tracking-[.12em] text-[#6b655a]"></div>नमूना लेने के लिए <span className="mono">IS 1199 (Part 1):2018</span> और परीक्षण के लिए <span className="mono">IS 516</span> के भाग लागू होते हैं…</SketchBox>
          </div>
          <Note className="mt-3 text-right" rotate={-3}>Same intelligence. In your language.</Note>
        </div>
      </Chapter>

      {/* ------------------------------------------------ CTA + footer */}
      <section className="relative mx-auto max-w-[900px] px-5 pb-6 pt-10 text-center md:px-8">
        <Reveal>
          <h2 className="display-font text-[34px] leading-tight md:text-[40px]">Start with a requirement.</h2>
          <p className="mt-2 text-[15px] text-[#4a453c]">Describe what you need to buy — we&apos;ll find the standards, show the evidence and draft the tender.</p>
          <form onSubmit={(e) => { e.preventDefault(); router.push(q.trim() ? `/chat?q=${encodeURIComponent(q.trim())}` : "/chat"); }} className="mx-auto mt-6 flex max-w-[640px] gap-2">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. LED street lights for a municipal road" aria-label="Your procurement requirement"
              className="min-w-0 flex-1 rounded-lg border border-[#1d1b17]/20 bg-[#fffaf0] px-4 py-3 text-[15px] outline-none focus:border-[#1f3a33]" />
            <button className="inline-flex items-center gap-2 rounded-lg bg-[#1f3a33] px-5 text-[15px] font-medium text-[#f5ecdb]">Ask <Icon name="arrow-right" size={16} /></button>
          </form>
          <div className="mt-4 flex justify-center gap-4 text-[14px]">
            <Link href="/signup" className="font-medium text-[#1f3a33]">Create a free account</Link>
            <span className="text-[#1d1b17]/30">·</span>
            <Link href="/analyze" className="text-[#1f3a33]">Check a tender PDF</Link>
          </div>
        </Reveal>
      </section>
      <footer className="relative">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/landing/skyline-footer.webp" alt="Pencil sketch of an Indian boulevard with India Gate" className="block w-full select-none" />
        <div className="border-t border-[#1d1b17]/10 bg-[#efe3cc] py-3 text-center text-[12px] text-[#1d1b17]/65">BIS Inspector · built on the BIS standards catalogue · Qdrant · Memgraph · MongoDB</div>
      </footer>
    </div>
  );
}
