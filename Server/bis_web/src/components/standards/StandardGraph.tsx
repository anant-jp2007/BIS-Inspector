"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { standardHref } from "@/lib/is";
import { TYPE_ORDER, typeMeta } from "@/lib/stdtypes";
import { useBasket } from "@/components/layout/providers";
import { ErrorBox, IndexBadge, Spinner, TypeBadge } from "@/components/ui/ui";

type GNode = {
  id: string; label: string; title?: string; kind: string; std_type?: string; std_type_label?: string;
  indexed?: boolean; focus?: boolean; relation?: string; count?: number; x: number; y: number; parent?: string; depth: number;
};
type GEdge = { source: string; target: string; type: string; label: string };

const REL_STYLE: Record<string, { color: string; dash?: string; name: string }> = {
  "Normative reference": { color: "#2b4c6f", name: "Normative reference (cites)" },
  "Referenced by": { color: "#b5690e", name: "Referenced by (cited in)" },
  Committee: { color: "#8b9096", dash: "5 4", name: "Department → Committee → Standard" },
  Department: { color: "#8b9096", dash: "5 4", name: "" },
  Classification: { color: "#9a7b55", dash: "2 4", name: "Group → SubGroup → SubSubGroup" },
  Other: { color: "#6b4e9b", name: "Other relationship" },
};
const relKey = (label: string) => (REL_STYLE[label] ? label : "Other");
const HIER_KINDS = new Set(["department", "committee", "group", "subgroup", "subsubgroup"]);
const MAX_ALLIED = 30;

function short(s: string, n: number) { return s.length > n ? s.slice(0, n - 1) + "…" : s; }

export default function StandardGraph({ focus, height = 560 }: { focus: string; height?: number }) {
  const basket = useBasket();
  const [nodes, setNodes] = useState<Map<string, GNode>>(new Map());
  const [edges, setEdges] = useState<GEdge[]>([]);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [expanding, setExpanding] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [hiddenRels, setHiddenRels] = useState<Set<string>>(new Set());
  const [hiddenTypes, setHiddenTypes] = useState<Set<string>>(new Set());
  const [showHierarchy, setShowHierarchy] = useState(true);
  const [total, setTotal] = useState(0);
  const [view, setView] = useState({ x: -520, y: -300, w: 1040, h: 600 });
  const [limit, setLimit] = useState(MAX_ALLIED);
  const fitTo = useCallback((list: GNode[]) => {
    if (!list.length) return;
    const xs = list.map((n) => n.x), ys = list.map((n) => n.y);
    const minX = Math.min(...xs) - 110, maxX = Math.max(...xs) + 110, minY = Math.min(...ys) - 50, maxY = Math.max(...ys) + 50;
    const el = svgRef.current;
    const aspect = el && el.clientWidth ? el.clientHeight / el.clientWidth : 0.55;
    let w = maxX - minX, h = maxY - minY;
    if (h / w > aspect) w = h / aspect; else h = w * aspect;
    setView({ x: (minX + maxX) / 2 - w / 2, y: (minY + maxY) / 2 - h / 2, w, h });
  }, []);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const load = useCallback(async () => {
    setLoading(true); setError(""); setSelected(null);
    try {
      const g = await api.neighbors(focus, 80, true);
      const map = new Map<string, GNode>();
      const f = g.nodes.find((n: any) => n.focus);
      map.set(f.id, { ...f, x: 0, y: 0, depth: 0 });
      const allied = g.nodes.filter((n: any) => n.kind === "standard" && !n.focus);
      setTotal(allied.length);
      allied.sort((a: any, b: any) => TYPE_ORDER.indexOf(a.std_type) - TYPE_ORDER.indexOf(b.std_type));
      const shown = allied.slice(0, limit);
      // Inner ring: standards this one cites. Outer ring: standards that cite it. Left side: hierarchies.
      const cites = shown.filter((n: any) => n.relation === "Normative reference");
      const citedBy = shown.filter((n: any) => n.relation !== "Normative reference");
      const place = (list: any[], r: number) => list.forEach((n: any, i: number) => {
        const t = list.length === 1 ? 0 : -80 + (160 * i) / (list.length - 1);
        const rad = (t * Math.PI) / 180, rr = r + (i % 2 ? 34 : 0);
        map.set(n.id, { ...n, x: Math.cos(rad) * rr, y: Math.sin(rad) * rr, parent: f.id, depth: 1 });
      });
      const r1 = Math.max(220, cites.length * 13);
      place(cites, r1);
      place(citedBy, cites.length ? r1 + 190 : Math.max(220, citedBy.length * 13));
      // Organisation tree (upper left) and classification tree (lower left) are separate chains.
      const org = ["committee", "department"], cls = ["subsubgroup", "subgroup", "group"];
      org.forEach((k, i) => { const n = g.nodes.find((x: any) => x.kind === k); if (n) map.set(n.id, { ...n, x: -250 - i * 190, y: -95, depth: 1 }); });
      cls.forEach((k, i) => { const n = g.nodes.find((x: any) => x.kind === k); if (n) map.set(n.id, { ...n, x: -250 - i * 190, y: 95, depth: 1 }); });
      setNodes(map);
      setEdges(g.edges.filter((e: any) => map.has(e.source) && map.has(e.target)));
      setExpanded(new Set([f.id]));
      fitTo(Array.from(map.values()));
    } catch (e: any) {
      setError(e.message || "Graph unavailable");
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus, limit]);

  useEffect(() => { load(); }, [load]);

  const expand = async (id: string) => {
    const p = nodes.get(id);
    if (!p || expanded.has(id)) return;
    setExpanding(id);
    try {
      const g = await api.neighbors(id, 24, false);
      const fresh = g.nodes.filter((n: any) => n.kind === "standard" && !nodes.has(n.id)).slice(0, 12);
      const base = Math.atan2(p.y, p.x);
      const next = new Map(nodes);
      fresh.forEach((n: any, i: number) => {
        const spread = Math.min(Math.PI * 0.9, 0.28 * Math.max(fresh.length - 1, 1));
        const t = fresh.length === 1 ? base : base - spread / 2 + (spread * i) / (fresh.length - 1);
        const rr = 150 + (i % 2 ? 30 : 0);
        next.set(n.id, { ...n, focus: false, x: p.x + Math.cos(t) * rr, y: p.y + Math.sin(t) * rr, parent: id, depth: p.depth + 1 });
      });
      setNodes(next);
      fitTo(Array.from(next.values()));
      const known = new Set(edges.map((e) => `${e.source}|${e.target}|${e.type}`));
      setEdges([...edges, ...g.edges.filter((e: any) => next.has(e.source) && next.has(e.target) && !known.has(`${e.source}|${e.target}|${e.type}`))]);
      setExpanded(new Set([...expanded, id]));
      if (!fresh.length) setError(`${id} has no further related standards in the graph.`);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setExpanding(null);
    }
  };

  const relsPresent = useMemo(() => Array.from(new Set(edges.filter((e) => !["Committee", "Department", "Classification"].includes(e.label)).map((e) => relKey(e.label)))), [edges]);
  const typesPresent = useMemo(() => TYPE_ORDER.filter((t) => Array.from(nodes.values()).some((n) => n.kind === "standard" && !n.focus && n.std_type === t)), [nodes]);

  const visibleNode = useCallback((n: GNode) => {
    if (n.focus) return true;
    if (HIER_KINDS.has(n.kind)) return showHierarchy;
    if (n.std_type && hiddenTypes.has(n.std_type)) return false;
    if (n.relation && hiddenRels.has(relKey(n.relation))) return false;
    return true;
  }, [showHierarchy, hiddenTypes, hiddenRels]);

  const vis = useMemo(() => Array.from(nodes.values()).filter(visibleNode), [nodes, visibleNode]);
  const visIds = useMemo(() => new Set(vis.map((n) => n.id)), [vis]);
  const visEdges = edges.filter((e) => visIds.has(e.source) && visIds.has(e.target) && !hiddenRels.has(relKey(e.label)));
  const active = hover || selected;
  const neighborsOfActive = useMemo(() => {
    if (!active) return null;
    const s = new Set([active]);
    edges.forEach((e) => { if (e.source === active) s.add(e.target); if (e.target === active) s.add(e.source); });
    return s;
  }, [active, edges]);

  const onWheel = (e: React.WheelEvent) => {
    const k = e.deltaY > 0 ? 1.12 : 0.89;
    const rect = svgRef.current!.getBoundingClientRect();
    const mx = view.x + ((e.clientX - rect.left) / rect.width) * view.w;
    const my = view.y + ((e.clientY - rect.top) / rect.height) * view.h;
    const w = Math.min(Math.max(view.w * k, 300), 5000), h = (view.h * w) / view.w;
    setView({ x: mx - ((mx - view.x) * w) / view.w, y: my - ((my - view.y) * h) / view.h, w, h });
  };
  const onDown = (e: React.PointerEvent) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; };
  const onMove = (e: React.PointerEvent) => {
    if (!drag.current) return;
    const rect = svgRef.current!.getBoundingClientRect();
    setView((v) => ({ ...v, x: drag.current!.vx - ((e.clientX - drag.current!.x) / rect.width) * v.w, y: drag.current!.vy - ((e.clientY - drag.current!.y) / rect.height) * v.h }));
  };
  const onUp = () => { drag.current = null; };
  const zoom = (k: number) => setView((v) => { const w = v.w * k, h = v.h * k; return { x: v.x + (v.w - w) / 2, y: v.y + (v.h - h) / 2, w, h }; });

  const sel = selected ? nodes.get(selected) : null;
  const toggleSet = (s: Set<string>, v: string, set: (x: Set<string>) => void) => { const n = new Set(s); if (n.has(v)) n.delete(v); else n.add(v); set(n); };

  if (loading) return <div className="flex items-center justify-center gap-2 rounded-2xl border border-[var(--line)] bg-white text-sm text-black/50" style={{ height }}><Spinner /> Loading relationships…</div>;
  if (error && nodes.size === 0) return <ErrorBox message={error} onRetry={load} />;

  return (
    <div className="grid gap-4 min-[1100px]:grid-cols-[1fr_260px]">
      <div className="min-w-0">
        <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[12px]">
          <span className="text-black/45">Relationships:</span>
          {relsPresent.map((r) => (
            <button key={r} aria-pressed={!hiddenRels.has(r)} onClick={() => toggleSet(hiddenRels, r, setHiddenRels)} className={`flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 ${hiddenRels.has(r) ? "border-black/10 text-black/35 line-through" : "border-black/15 bg-white"}`}>
              <span className="h-0.5 w-3" style={{ background: REL_STYLE[r]?.color }} />{r}
            </button>
          ))}
          <button aria-pressed={showHierarchy} onClick={() => setShowHierarchy((v) => !v)} className={`rounded-full border px-2.5 py-0.5 ${showHierarchy ? "border-black/15 bg-white" : "border-black/10 text-black/35 line-through"}`}>Organisation & classification</button>
          {relsPresent.length === 0 && <span className="text-black/45">No standard-to-standard links recorded for this standard.</span>}
        </div>
        {typesPresent.length > 0 && (
          <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[12px]">
            <span className="text-black/45">Standard types:</span>
            {typesPresent.map((t) => { const m = typeMeta(t); const off = hiddenTypes.has(t); return (
              <button key={t} onClick={() => toggleSet(hiddenTypes, t, setHiddenTypes)} className="rounded-full px-2.5 py-0.5" style={off ? { background: "#f1f1ee", color: "#aaa", textDecoration: "line-through" } : { background: m.bg, color: m.color }}>{m.label}</button>); })}
          </div>
        )}
        <div className="relative overflow-hidden rounded-2xl border border-[var(--line)] bg-[#fbfbf9]" style={{ height }}>
          <svg ref={svgRef} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} className="h-full w-full touch-none select-none"
            onWheel={onWheel} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerLeave={onUp} role="img" aria-label={`Relationship graph for ${focus}`}>
            <defs>
              {Object.entries(REL_STYLE).map(([k, s]) => (
                <marker key={k} id={`arr-${k.replace(/\W/g, "")}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                  <path d="M0,0 L10,5 L0,10 z" fill={s.color} />
                </marker>
              ))}
            </defs>
            {visEdges.map((e, i) => {
              const a = nodes.get(e.source)!, b = nodes.get(e.target)!;
              const st = REL_STYLE[relKey(e.label)];
              const dim = neighborsOfActive && !(neighborsOfActive.has(a.id) && neighborsOfActive.has(b.id));
              const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
              const pad = 46;
              return <line key={i} x1={a.x + (dx / len) * pad} y1={a.y + (dy / len) * 16} x2={b.x - (dx / len) * pad} y2={b.y - (dy / len) * 16}
                stroke={st.color} strokeWidth={1.4} strokeDasharray={st.dash} opacity={dim ? 0.12 : 0.75}
                markerEnd={HIER_KINDS.has(a.kind) || HIER_KINDS.has(b.kind) ? undefined : `url(#arr-${relKey(e.label).replace(/\W/g, "")})`} />;
            })}
            {vis.map((n) => {
              const dim = neighborsOfActive && !neighborsOfActive.has(n.id);
              const isSel = selected === n.id;
              if (n.kind === "standard") {
                const m = typeMeta(n.std_type);
                const w = n.focus ? 168 : 132, h = n.focus ? 40 : 30;
                return (
                  <g key={n.id} transform={`translate(${n.x - w / 2},${n.y - h / 2})`} opacity={dim ? 0.25 : 1} className="cursor-pointer outline-none"
                    tabIndex={0} role="button" aria-label={`${n.id}, ${n.std_type_label || "standard"}${n.relation ? ", " + n.relation : ""}`}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSelected(n.id); } }}
                    onPointerDown={(e) => e.stopPropagation()} onClick={() => setSelected(n.id)} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
                    <title>{`${n.id}${n.title ? "\n" + n.title : ""}\n${n.std_type_label || ""}${n.indexed ? "" : " · catalogue only"}`}</title>
                    <rect width={w} height={h} rx={8} fill={n.focus ? "#2b4c6f" : "#fff"} stroke={n.focus ? "#2b4c6f" : m.color}
                      strokeWidth={isSel ? 2.6 : 1.3} strokeDasharray={!n.focus && !n.indexed ? "4 3" : undefined} />
                    {!n.focus && <rect width={5} height={h} rx={2} fill={m.color} />}
                    <text x={w / 2 + (n.focus ? 0 : 2)} y={n.focus ? 17 : h / 2 + 4} textAnchor="middle" fontSize={n.focus ? 12.5 : 11}
                      fontFamily="Consolas, monospace" fontWeight={600} fill={n.focus ? "#fff" : "#1d2a36"}>{short(n.id, n.focus ? 26 : 21)}</text>
                    {n.focus && <text x={w / 2} y={31} textAnchor="middle" fontSize={9.5} fill="#dbe4ee">{short(n.title || "", 30)}</text>}
                    {expanded.has(n.id) && !n.focus && <circle cx={w - 6} cy={6} r={3} fill={m.color} />}
                  </g>
                );
              }
              const isOrg = n.kind === "department" || n.kind === "committee";
              const w = 150, h = 34;
              return (
                <g key={n.id} transform={`translate(${n.x - w / 2},${n.y - h / 2})`} opacity={dim ? 0.25 : 1} className="cursor-pointer"
                  onPointerDown={(e) => e.stopPropagation()} onClick={() => setSelected(n.id)} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
                  <title>{`${n.kind}: ${n.label}${n.title && n.title !== n.label ? "\n" + n.title : ""}`}</title>
                  <rect width={w} height={h} rx={h / 2} fill={n.kind === "department" ? "#1f3a55" : isOrg ? "#eef1f4" : "#f5efe6"}
                    stroke={isOrg ? "#8b9096" : "#9a7b55"} strokeWidth={isSel ? 2.4 : 1} />
                  <text x={w / 2} y={13} textAnchor="middle" fontSize={8.5} letterSpacing={1} fill={n.kind === "department" ? "#b9c7d6" : "#7a7f85"}>{n.kind.toUpperCase()}</text>
                  <text x={w / 2} y={26} textAnchor="middle" fontSize={10.5} fontWeight={600} fill={n.kind === "department" ? "#fff" : "#26313b"}>{short(isOrg ? n.label : n.title || n.label, 24)}</text>
                </g>
              );
            })}
          </svg>
          <div className="absolute right-3 top-3 flex flex-col gap-1">
            <button onClick={() => zoom(0.8)} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-sm" aria-label="Zoom in">+</button>
            <button onClick={() => zoom(1.25)} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-sm" aria-label="Zoom out">−</button>
            <button onClick={() => fitTo(Array.from(nodes.values()).filter(visibleNode))} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-[11px]" aria-label="Fit to view" title="Fit to view">⤢</button>
            <button onClick={load} className="h-8 w-8 rounded-lg border border-[var(--line)] bg-white text-[11px]" aria-label="Reset" title="Reset layout">⟲</button>
          </div>
          <div className="absolute bottom-3 left-3 rounded-lg bg-white/90 px-2.5 py-1.5 text-[11px] text-black/50">
            {total > limit ? <><button onClick={() => setLimit(80)} className="font-medium text-[var(--blue)] hover:underline">Showing {limit} of {total} · Show all</button> · </> : ""}Scroll to zoom · drag to pan · click a node
          </div>
        </div>
        {error && nodes.size > 0 && <div className="mt-2 text-xs text-black/50">{error}</div>}
      </div>

      <aside className="space-y-3">
        <div className="card rounded-2xl p-4">
          {sel ? (
            <div>
              <div className="label">{sel.kind === "standard" ? (sel.focus ? "Focused standard" : sel.relation || "Standard") : sel.kind}</div>
              <div className={`${sel.kind === "standard" ? "mono" : ""} mt-1 text-[15px] font-semibold`}>{sel.kind === "standard" ? sel.id : sel.label}</div>
              {sel.title && sel.title !== sel.label && <div className="mt-1 text-[13px] leading-5 text-black/65">{sel.title}</div>}
              {sel.kind === "standard" && <div className="mt-2 flex flex-wrap gap-1.5"><TypeBadge type={sel.std_type} label={sel.std_type_label} size="xs" /><IndexBadge indexed={!!sel.indexed} /></div>}
              {sel.count ? <div className="mt-2 text-xs text-black/55">{sel.count} standards under this committee</div> : null}
              {sel.kind === "standard" && (
                <div className="mt-4 grid gap-1.5">
                  {!expanded.has(sel.id) && <button onClick={() => expand(sel.id)} disabled={!!expanding} className="rounded-lg bg-[var(--blue)] px-3 py-2 text-sm text-white disabled:opacity-50">{expanding === sel.id ? "Expanding…" : "Expand relationships"}</button>}
                  <button onClick={() => basket.toggle({ is_number: sel.id, title: sel.title || "", type: (sel.std_type || "general") as any, type_label: sel.std_type_label || "General", indexed: !!sel.indexed })}
                    className="rounded-lg border border-[var(--line)] bg-white px-3 py-2 text-sm">{basket.has(sel.id) ? "✓ In tender basket" : "+ Add to tender"}</button>
                  {!sel.focus && <Link href={`/graph?id=${encodeURIComponent(sel.id)}`} className="rounded-lg border border-[var(--line)] bg-white px-3 py-2 text-center text-sm no-underline">Focus graph here</Link>}
                  <Link href={standardHref(sel.id)} className="rounded-lg px-3 py-2 text-center text-sm text-[var(--blue)] no-underline hover:underline">Open standard →</Link>
                </div>
              )}
            </div>
          ) : (
            <div className="text-[13px] leading-5 text-black/55">Select a node to see details, expand its relationships or add it to the tender basket.</div>
          )}
        </div>
        <div className="card rounded-2xl p-4 text-[12px]">
          <div className="label mb-2">Legend</div>
          <div className="space-y-1.5">
            <div className="flex items-center gap-2"><span className="inline-block h-3.5 w-6 rounded bg-[#2b4c6f]" />Focused standard</div>
            <div className="flex items-center gap-2"><span className="inline-block h-3.5 w-6 rounded border border-[#2b4c6f] bg-white" />Full text indexed</div>
            <div className="flex items-center gap-2"><span className="inline-block h-3.5 w-6 rounded border border-dashed border-[#2b4c6f] bg-white" />Catalogue only</div>
            <div className="flex items-center gap-2"><span className="inline-block h-3.5 w-6 rounded-full border border-[#8b9096] bg-[#eef1f4]" />Department / committee</div>
            <div className="flex items-center gap-2"><span className="inline-block h-3.5 w-6 rounded-full border border-[#9a7b55] bg-[#f5efe6]" />Classification group</div>
            <div className="mt-2 border-t border-[var(--line)] pt-2" />
            {Object.entries(REL_STYLE).filter(([, s]) => s.name).map(([k, s]) => (
              <div key={k} className="flex items-center gap-2"><svg width="24" height="6"><line x1="0" y1="3" x2="24" y2="3" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} /></svg>{s.name}</div>
            ))}
            <div className="mt-2 border-t border-[var(--line)] pt-2 text-black/45">Colour stripe = standard type</div>
          </div>
        </div>
      </aside>
    </div>
  );
}
