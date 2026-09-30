"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { typeMeta } from "@/lib/stdtypes";

type Dept = { alias: string; name: string; committees: number; standards: number };
type Cttee = { code: string; title: string; standards: number; indexed: number };
type Std = { is_number: string; title: string; type: string; type_label: string; indexed: boolean };

type N = {
  id: string; x: number; y: number; w: number; h: number;
  kind: "dept" | "cttee" | "std" | "group" | "section" | "related" | "more";
  label: string; sub?: string; color?: string; active?: boolean; dashed?: boolean; tip?: string; onClick?: () => void;
};
type E = { from: string; to: string; color: string; dashed?: boolean; active?: boolean };

const X = { dept: 0, cttee: 290, std: 610, group: 1010, leaf: 1190 };
const CAP = { section: 14, related: 22 };

/** Show a window of siblings around the selected item; the rest collapse into "N more" nodes. */
function windowed<T>(items: T[], sel: number, radius: number): { list: T[]; before: number; after: number } {
  if (items.length <= radius * 2 + 1) return { list: items, before: 0, after: 0 };
  const center = sel < 0 ? radius : sel;
  let start = Math.max(0, center - radius);
  const end = Math.min(items.length, start + radius * 2 + 1);
  start = Math.max(0, end - (radius * 2 + 1));
  return { list: items.slice(start, end), before: start, after: items.length - end };
}

const short = (s: string, n: number) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");

/** Tree graph of the catalogue path: Department → Committees → Standards → Sections & related standards. */
export default function CatalogueTree({ depts, dept, cttees, cttee, stds, std, detail, onDept, onCttee, onStd, loading }: {
  depts: Dept[]; dept: Dept | null; cttees: Cttee[] | null; cttee: Cttee | null; stds: Std[] | null; std: string | null; detail: any;
  onDept: (d: Dept) => void; onCttee: (c: Cttee) => void; onStd: (id: string) => void; loading: string;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [view, setView] = useState({ x: -100, y: -400, w: 1500, h: 800 });
  const [hover, setHover] = useState<string | null>(null);
  const [radius, setRadius] = useState({ d: 5, c: 5, s: 6 });
  const grow = (k: "d" | "c" | "s") => setRadius((r) => ({ ...r, [k]: r[k] + 8 }));
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);

  const { nodes, edges } = useMemo(() => {
    const nodes: N[] = [];
    const edges: E[] = [];
    const column = <T,>(items: T[], centerY: number, gap: number, make: (it: T, y: number) => N) =>
      items.map((it, i) => make(it, centerY + (i - (items.length - 1) / 2) * gap));

    const withMore = <T,>(items: T[], selIdx: number, r: number, level: "d" | "c" | "s", x: number, w: number) => {
      const { list, before, after } = windowed(items, selIdx, r);
      const out: (T | { more: string; n: number })[] = [];
      if (before) out.push({ more: `↑ ${before} more`, n: before });
      out.push(...list);
      if (after) out.push({ more: `↓ ${after} more`, n: after });
      return { out, moreNode: (m: { more: string }, y: number, key: string) => ({ id: `${level}:more:${key}`, x, y, w, h: 24, kind: "more", label: `${m.more} — click to show`, onClick: () => grow(level) } as N) };
    };
    const isMore = (v: any): v is { more: string; n: number } => v && typeof v === "object" && "more" in v;

    // Level 1: departments
    const dw = withMore(depts, depts.findIndex((d) => d.alias === dept?.alias), radius.d, "d", X.dept, 210);
    const deptNodes = column(dw.out, 0, 40, (d, y) => isMore(d) ? dw.moreNode(d, y, d.more[0]) : ({
      id: `d:${d.alias}`, x: X.dept, y, w: 210, h: 32, kind: "dept", label: d.alias, sub: short(d.name, 22),
      active: dept?.alias === d.alias, tip: `${d.name}\n${d.committees} committees · ${d.standards} standards`, onClick: () => onDept(d),
    } as N));
    nodes.push(...deptNodes);
    const dNode = deptNodes.find((n) => n.active);

    // Level 2: committees of the selected department
    let cNode: N | undefined;
    if (dNode && cttees) {
      const cw = withMore(cttees, cttees.findIndex((c) => c.code === cttee?.code), radius.c, "c", X.cttee, 250);
      const cn = column(cw.out, dNode.y, 40, (c, y) => isMore(c) ? cw.moreNode(c, y, c.more[0]) : ({
        id: `c:${c.code}`, x: X.cttee, y, w: 250, h: 32, kind: "cttee", label: c.code, sub: short(c.title, 26),
        active: cttee?.code === c.code, tip: `${c.code} — ${c.title}\n${c.standards} standards · ${c.indexed} indexed`, onClick: () => onCttee(c),
      } as N));
      nodes.push(...cn);
      cn.filter((n) => n.kind !== "more").forEach((n) => edges.push({ from: dNode.id, to: n.id, color: "#8b9096", active: n.active }));
      cNode = cn.find((n) => n.active);
    }

    // Level 3: standards of the selected committee (type-coloured, capped)
    let sNode: N | undefined;
    if (cNode && stds) {
      // A related standard opened by drill-in may belong to another committee: pin it at the top of the column.
      const pinned = !!std && !stds.some((x) => x.is_number === std);
      const list: Std[] = pinned ? [{ is_number: std!, title: detail?.standard?.is_number === std ? detail.standard.title : "",
        type: detail?.standard?.type || "general", type_label: detail?.standard?.type_label || "General", indexed: !!detail?.standard?.indexed }, ...stds] : stds;
      const sw = withMore(list, list.findIndex((x) => x.is_number === std), radius.s, "s", X.std, 330);
      const sn = column(sw.out, cNode.y, 38, (s, y) => !isMore(s) ? ({
        id: `s:${s.is_number}`, x: X.std, y, w: 330, h: 30, kind: "std", label: s.is_number, sub: short(s.title, 26),
        color: typeMeta(s.type).color, dashed: !s.indexed, active: std === s.is_number,
        tip: `${s.is_number}\n${s.title}\n${s.type_label}${s.indexed ? " · full text indexed" : " · catalogue only"}`, onClick: () => onStd(s.is_number),
      } as N) : sw.moreNode(s, y, s.more[0]));
      nodes.push(...sn);
      sn.filter((n) => n.kind !== "more").forEach((n) => edges.push({ from: cNode!.id, to: n.id, color: n.color || "#b7bcc2", active: n.active,
        dashed: pinned && n.label === std }));
      if (pinned) { const pn = sn.find((n) => n.label === std); if (pn) pn.sub = "opened via related standard"; }
      sNode = sn.find((n) => n.active);
    }

    // Level 4/5: sections and related standards of the selected standard
    if (sNode && detail && detail.standard?.is_number === std) {
      const secs = (detail.sections || []).filter((x: any) => (x.hn || x.ht) && (x.level || 1) <= 2).slice(0, CAP.section);
      const rel = [...(detail.related || [])].sort((a: any, b: any) => (a.relation === b.relation ? 0 : a.relation === "Normative reference" ? -1 : 1)).slice(0, CAP.related);
      const hs = Math.max(secs.length, 1) * 26, hr = Math.max(rel.length, 1) * 32;
      const total = hs + hr + 50;
      const secY = sNode.y - total / 2 + hs / 2, relY = sNode.y + total / 2 - hr / 2;
      const gS: N = { id: "g:sec", x: X.group, y: secY, w: 150, h: 28, kind: "group", label: `Sections · ${(detail.sections || []).length}`, sub: detail.standard.indexed ? "" : "not indexed" };
      const gR: N = { id: "g:rel", x: X.group, y: relY, w: 150, h: 28, kind: "group", label: `Related · ${(detail.related || []).length}` };
      nodes.push(gS, gR);
      edges.push({ from: sNode.id, to: gS.id, color: "#6b7075", active: true }, { from: sNode.id, to: gR.id, color: "#6b7075", active: true });
      column(secs, secY, 26, (x: any, y) => ({
        id: `x:${x.uid}`, x: X.leaf, y, w: 250, h: 22, kind: "section", label: `§ ${x.hn || ""} ${short(x.ht || "", 28)}`.trim(),
        tip: `${x.hn} ${x.ht}${x.pages?.length ? ` · p. ${x.pages.join(", ")}` : ""}\n\n${(x.text || "").slice(0, 280)}`,
      } as N)).forEach((n) => { nodes.push(n); edges.push({ from: gS.id, to: n.id, color: "#a7abb0" }); });
      column(rel, relY, 32, (r: any, y) => ({
        id: `r:${r.is_number}`, x: X.leaf, y, w: 250, h: 26, kind: "related", label: r.is_number, sub: r.relation === "Normative reference" ? "cites" : "cited by",
        color: typeMeta(r.type).color, dashed: !r.indexed, tip: `${r.relation === "Normative reference" ? "Cited by this standard" : "Cites this standard"}\n${r.is_number} — ${r.title}\n${r.type_label}`,
        onClick: () => onStd(r.is_number),
      } as N)).forEach((n) => { nodes.push(n); edges.push({ from: gR.id, to: n.id, color: n.color!, dashed: n.sub === "cited by" }); });
    }
    return { nodes, edges };
  }, [depts, dept, cttees, cttee, stds, std, detail, onDept, onCttee, onStd, radius]);

  const fit = useCallback(() => {
    if (!nodes.length) return;
    const el = svgRef.current;
    const aspect = el && el.clientWidth ? el.clientHeight / el.clientWidth : 0.5;
    const minX = Math.min(...nodes.map((n) => n.x)) - 30, maxX = Math.max(...nodes.map((n) => n.x + n.w)) + 30;
    // keep the active path in view vertically; very tall columns can be scrolled/panned
    const ys = nodes.flatMap((n) => [n.y - n.h / 2, n.y + n.h / 2]);
    const minY = Math.min(...ys) - 60, maxY = Math.max(...ys) + 60;
    let w = maxX - minX, h = maxY - minY;
    if (h / w > aspect) w = h / aspect; else h = w * aspect;
    setView({ x: (minX + maxX) / 2 - w / 2, y: (minY + maxY) / 2 - h / 2, w, h });
  }, [nodes]);
  // Re-fit only when the selected path or loaded content changes (not on every hover/re-render).
  const fitRef = useRef(fit);
  useEffect(() => { fitRef.current = fit; }, [fit]);
  const pathKey = `${dept?.alias}|${cttee?.code}|${std}|${detail?.standard?.is_number}|${cttees?.length}|${stds?.length}`;
  useEffect(() => { fitRef.current(); }, [pathKey, radius]);
  const selKey = `${dept?.alias}|${cttee?.code}`;
  useEffect(() => { setRadius({ d: 5, c: 5, s: 6 }); }, [selKey]);

  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const onWheel = (e: React.WheelEvent) => {
    const k = e.deltaY > 0 ? 1.12 : 0.89, r = svgRef.current!.getBoundingClientRect();
    const mx = view.x + ((e.clientX - r.left) / r.width) * view.w, my = view.y + ((e.clientY - r.top) / r.height) * view.h;
    const w = Math.min(Math.max(view.w * k, 400), 8000), h = (view.h * w) / view.w;
    setView({ x: mx - ((mx - view.x) * w) / view.w, y: my - ((my - view.y) * h) / view.h, w, h });
  };
  const onMove = (e: React.PointerEvent) => {
    if (!drag.current) return;
    const r = svgRef.current!.getBoundingClientRect();
    setView((v) => ({ ...v, x: drag.current!.vx - ((e.clientX - drag.current!.x) / r.width) * v.w, y: drag.current!.vy - ((e.clientY - drag.current!.y) / r.height) * v.h }));
  };

  return (
    <div className="relative overflow-hidden rounded-2xl border border-[var(--line)] bg-[#fbfbf9]">
      <svg ref={svgRef} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} className="h-[640px] w-full touch-none select-none"
        onWheel={onWheel} onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; }}
        onPointerMove={onMove} onPointerUp={() => (drag.current = null)} onPointerLeave={() => (drag.current = null)}
        role="img" aria-label="Catalogue tree: departments, committees, standards, sections and related standards">
        {/* column headings */}
        {[["DEPARTMENTS", X.dept], ["COMMITTEES", X.cttee], ["STANDARDS", X.std], ["STANDARD CONTENT", X.group]].map(([t, x]) => (
          (t === "DEPARTMENTS" || (t === "COMMITTEES" && dept) || (t === "STANDARDS" && cttee) || (t === "STANDARD CONTENT" && std)) &&
          <text key={t as string} x={x as number} y={view.y + view.h * 0.04} fontSize={Math.max(11, view.w / 110)} letterSpacing={1.5} fill="#8b9096" fontWeight={600}>{t}</text>
        ))}
        {edges.map((e, i) => {
          const a = byId.get(e.from), b = byId.get(e.to);
          if (!a || !b) return null;
          const x1 = a.x + a.w, x2 = b.x, mx = (x1 + x2) / 2;
          const dim = hover && hover !== e.from && hover !== e.to;
          return <path key={i} d={`M${x1},${a.y} C${mx},${a.y} ${mx},${b.y} ${x2},${b.y}`} fill="none" stroke={e.color}
            strokeWidth={e.active ? 2.2 : 1.1} strokeDasharray={e.dashed ? "4 4" : undefined} opacity={dim ? 0.15 : e.active ? 0.9 : 0.45} />;
        })}
        {nodes.map((n) => {
          const clickable = !!n.onClick;
          const dim = hover && hover !== n.id && !edges.some((e) => (e.from === hover && e.to === n.id) || (e.to === hover && e.from === n.id));
          const common = {
            transform: `translate(${n.x},${n.y - n.h / 2})`, opacity: dim ? 0.35 : 1,
            onMouseEnter: () => setHover(n.id), onMouseLeave: () => setHover(null),
            onPointerDown: (e: React.PointerEvent) => e.stopPropagation(),
            onClick: n.onClick, style: { cursor: clickable ? "pointer" : "default" },
            tabIndex: clickable ? 0 : undefined, role: clickable ? "button" : undefined,
            "aria-label": clickable ? `${n.label}${n.sub ? ", " + n.sub : ""}` : undefined,
            onKeyDown: (e: React.KeyboardEvent) => { if (clickable && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); n.onClick!(); } },
          };
          if (n.kind === "dept" || n.kind === "cttee") {
            const dark = n.kind === "dept" && n.active;
            return (
              <g key={n.id} {...common}>
                {n.tip && <title>{n.tip}</title>}
                <rect width={n.w} height={n.h} rx={n.h / 2} fill={dark ? "#1f3a55" : n.active ? "#e8eef5" : "#fff"} stroke={n.active ? "#2b4c6f" : "#c9ced3"} strokeWidth={n.active ? 1.8 : 1} />
                <text x={14} y={n.h / 2 + 4} fontSize={12} fontWeight={700} fontFamily="Consolas, monospace" fill={dark ? "#fff" : "#1d2a36"}>{n.label}</text>
                <text x={n.kind === "dept" ? 58 : 76} y={n.h / 2 + 4} fontSize={11} fill={dark ? "#c9d6e3" : "#5b6470"}>{n.sub}</text>
              </g>
            );
          }
          if (n.kind === "std" || n.kind === "related") {
            return (
              <g key={n.id} {...common}>
                {n.tip && <title>{n.tip}</title>}
                <rect width={n.w} height={n.h} rx={7} fill={n.active ? n.color : "#fff"} stroke={n.color} strokeWidth={n.active ? 2 : 1.2} strokeDasharray={n.dashed && !n.active ? "4 3" : undefined} />
                {!n.active && <rect width={5} height={n.h} rx={2} fill={n.color} />}
                <text x={12} y={n.h / 2 + 4} fontSize={11.5} fontWeight={700} fontFamily="Consolas, monospace" fill={n.active ? "#fff" : "#1d2a36"}>{short(n.label, 24)}</text>
                {n.kind === "related"
                  ? <text x={n.w - 8} y={n.h / 2 + 4} textAnchor="end" fontSize={10} fill="#6b7075">{n.sub}</text>
                  : <text x={Math.min(12 + n.label.length * 7.2 + 10, 190)} y={n.h / 2 + 4} fontSize={10.5} fill={n.active ? "#eef2f6" : "#5b6470"}>{short(n.sub || "", Math.max(10, 44 - n.label.length))}</text>}
              </g>
            );
          }
          if (n.kind === "group") {
            return (
              <g key={n.id} {...common}>
                <rect width={n.w} height={n.h} rx={6} fill="#26313b" />
                <text x={12} y={n.h / 2 + 4} fontSize={11.5} fontWeight={600} fill="#fff">{n.label}</text>
                {n.sub && <text x={n.w + 8} y={n.h / 2 + 4} fontSize={10.5} fill="#8b9096">{n.sub}</text>}
              </g>
            );
          }
          if (n.kind === "section") {
            return (
              <g key={n.id} {...common}>
                {n.tip && <title>{n.tip}</title>}
                <rect width={n.w} height={n.h} rx={5} fill="#f4f4f0" stroke="#dcdcd6" />
                <text x={10} y={n.h / 2 + 4} fontSize={11} fill="#3b434b">{n.label}</text>
              </g>
            );
          }
          return (
            <g key={n.id} {...common}>
              <rect width={n.w} height={n.h} rx={n.h / 2} fill="transparent" stroke="#d6d9dc" strokeDasharray="3 3" />
              <text x={14} y={n.h / 2 + 4} fontSize={11} fill="#6b7075">{n.label}</text>
            </g>
          );
        })}
        {/* selected-standard title next to its node */}
        {(() => { const s = nodes.find((n) => n.kind === "std" && n.active); return s && !detail ? <text x={s.x + s.w + 12} y={s.y + 4} fontSize={11} fill="#6b7075">Loading content…</text> : null; })()}
      </svg>
      <div className="absolute right-3 top-3 flex flex-col gap-1">
        <button onClick={() => setView((v) => ({ x: v.x + v.w * 0.1, y: v.y + v.h * 0.1, w: v.w * 0.8, h: v.h * 0.8 }))} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-sm" aria-label="Zoom in">+</button>
        <button onClick={() => setView((v) => ({ x: v.x - v.w * 0.125, y: v.y - v.h * 0.125, w: v.w * 1.25, h: v.h * 1.25 }))} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-sm" aria-label="Zoom out">−</button>
        <button onClick={fit} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-[12px]" aria-label="Fit to view" title="Fit to view">⤢</button>
      </div>
      <div className="absolute bottom-3 left-3 flex flex-wrap items-center gap-3 rounded-lg bg-white/90 px-3 py-1.5 text-[11px] text-black/55">
        {loading ? <span className="font-medium text-[var(--blue)]">Loading…</span> : null}
        <span>Click a node to expand · scroll to zoom · drag to pan</span>
        <span className="flex items-center gap-1"><svg width="22" height="6"><line x1="0" y1="3" x2="22" y2="3" stroke="#2b4c6f" strokeWidth="2" /></svg>cites</span>
        <span className="flex items-center gap-1"><svg width="22" height="6"><line x1="0" y1="3" x2="22" y2="3" stroke="#2b4c6f" strokeWidth="2" strokeDasharray="4 3" /></svg>cited by</span>
        <span className="flex items-center gap-1"><span className="inline-block h-3 w-5 rounded border border-dashed border-[#2b4c6f]" />catalogue only</span>
      </div>
    </div>
  );
}
