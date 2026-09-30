"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

/* Small hand-drawn toolkit (no dependencies): seeded jitter gives "pencil" lines that stay stable between renders. */

export const INK = "#2f2c26";
export const SEPIA = "#9b6a3f";
export const PAPER = "#f5ecdb";

function rng(seed: number) {
  let s = seed % 2147483647 || 1;
  return () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
}

/** A slightly wobbly line from (x1,y1) to (x2,y2), drawn as a gentle quadratic curve. */
export function wobblyLine(x1: number, y1: number, x2: number, y2: number, seed = 1, amp = 1.6) {
  const r = rng(seed);
  const j = () => (r() - 0.5) * 2 * amp;
  const mx = (x1 + x2) / 2 + j() * 1.5, my = (y1 + y2) / 2 + j() * 1.5;
  return `M${x1 + j()},${y1 + j()} Q${mx},${my} ${x2 + j()},${y2 + j()}`;
}

/** Rectangle drawn with two overlapping pencil passes. */
export function sketchRect(w: number, h: number, seed = 1, amp = 1.4) {
  const p: string[] = [];
  for (let pass = 0; pass < 2; pass++) {
    const s = seed * 7 + pass * 101;
    p.push(wobblyLine(0, 0, w, 0, s + 1, amp), wobblyLine(w, 0, w, h, s + 2, amp), wobblyLine(w, h, 0, h, s + 3, amp), wobblyLine(0, h, 0, 0, s + 4, amp));
  }
  return p.join(" ");
}

/** Reveal-on-scroll: returns [ref, visible]. */
export function useInView<T extends Element>(threshold = 0.25): [React.RefObject<T | null>, boolean] {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    if (typeof IntersectionObserver === "undefined") { setSeen(true); return; }
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setSeen(true); io.disconnect(); } }, { threshold });
    io.observe(el);
    return () => io.disconnect();
  }, [seen, threshold]);
  return [ref, seen];
}

/** Fade/slide-in wrapper. */
export function Reveal({ children, delay = 0, className = "" }: { children: React.ReactNode; delay?: number; className?: string }) {
  const [ref, seen] = useInView<HTMLDivElement>(0.15);
  return (
    <div ref={ref} className={`transition-all duration-700 ease-out motion-reduce:transition-none ${seen ? "translate-y-0 opacity-100" : "translate-y-5 opacity-0"} ${className}`}
      style={{ transitionDelay: `${delay}ms` }}>
      {children}
    </div>
  );
}

/** A card with a hand-drawn border that adapts to its content size. */
export function SketchBox({ children, className = "", seed = 3, fill = "rgba(255,251,242,.82)", stroke = "#6f675b", tilt = 0, style }: {
  children: React.ReactNode; className?: string; seed?: number; fill?: string; stroke?: string; tilt?: number; style?: React.CSSProperties;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.offsetWidth, h: el.offsetHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <div ref={ref} className={`relative ${className}`} style={{ transform: tilt ? `rotate(${tilt}deg)` : undefined, ...style }}>
      <svg className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" aria-hidden>
        {size.w > 0 && <>
          <rect x={2} y={2} width={size.w - 4} height={size.h - 4} rx={6} fill={fill} />
          <path d={sketchRect(size.w - 4, size.h - 4, seed)} transform="translate(2,2)" fill="none" stroke={stroke} strokeWidth={1.1} strokeLinecap="round" opacity={0.85} />
        </>}
      </svg>
      <div className="relative">{children}</div>
    </div>
  );
}

/** Hand-drawn curved arrow that draws itself when scrolled into view. Coordinates are in the SVG's own box. */
export function SketchArrow({ d, color = SEPIA, width = 1.6, head = true, delay = 0, dashed = false, className = "", viewBox, style }: {
  d: string; color?: string; width?: number; head?: boolean; delay?: number; dashed?: boolean; className?: string; viewBox: string; style?: React.CSSProperties;
}) {
  const [ref, seen] = useInView<SVGSVGElement>(0.3);
  const id = `ah${useId().replace(/:/g, "")}`;
  return (
    <svg ref={ref} viewBox={viewBox} className={`pointer-events-none overflow-visible ${className}`} style={style} aria-hidden>
      <defs>
        <marker id={id} viewBox="0 0 12 12" refX="9" refY="6" markerWidth="9" markerHeight="9" orient="auto-start-reverse">
          <path d="M1,1.5 L10,6 L1,10.5" fill="none" stroke={color} strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" />
        </marker>
      </defs>
      <path d={d} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" pathLength={1}
        strokeDasharray={dashed ? "0.012 0.012" : 1} strokeDashoffset={dashed ? 0 : seen ? 0 : 1}
        opacity={dashed ? (seen ? 0.9 : 0) : 0.9}
        style={{ transition: `stroke-dashoffset 1.3s ease ${delay}ms, opacity .8s ease ${delay}ms` }}
        markerEnd={head ? `url(#${id})` : undefined} />
    </svg>
  );
}

/** Handwritten margin note. */
export function Note({ children, className = "", rotate = -3, style }: { children: React.ReactNode; className?: string; rotate?: number; style?: React.CSSProperties }) {
  return (
    <p className={`hand text-[20px] leading-[1.15] text-[#3b3730] ${className}`} style={{ transform: `rotate(${rotate}deg)`, ...style }}>{children}</p>
  );
}

/** Numbered chapter badge. */
export function ChapterBadge({ n }: { n: number }) {
  return (
    <span className="relative flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[#1f3a33] text-[20px] text-[#f5ecdb] shadow-[0_2px_0_rgba(0,0,0,.15)]" style={{ fontFamily: "var(--font-display)" }}>
      {n}
      <svg className="absolute -inset-1 h-[56px] w-[56px]" viewBox="0 0 56 56" aria-hidden>
        <path d="M28,3 C42,3 53,13 53,28 C53,42 42,53 28,53 C13,53 3,43 3,28 C3,14 13,4 27,3" fill="none" stroke="#1f3a33" strokeWidth={1} opacity={0.5} />
      </svg>
    </span>
  );
}
