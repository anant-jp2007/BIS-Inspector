"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";

const ForceGraph2D = dynamic(() => import("react-force-graph-2d"), { ssr: false });

const COLORS: Record<string, string> = {
  self: "#2B4C6F",
  referred: "#2E6B4F",
  refers_to_me: "#B5690E",
  sibling: "#6B5B95",
  committee: "#3E6FA0",
  standard: "#2E6B4F",
  department: "#1F3A5F",
  group: "#8A3B2F",
  subgroup: "#B5690E",
  subsubgroup: "#7A8B4A",
};

export default function Graph({
  nodes,
  edges,
  height = 620,
  navigate = true,
}: {
  nodes: any[];
  edges: any[];
  height?: number;
  navigate?: boolean;
}) {
  const fgRef = useRef<any>(null);
  const router = useRouter();
  const [selected, setSelected] = useState<any>(null);

  const data = useMemo(
    () => ({
      nodes: nodes.map((n) => ({ ...n })),
      links: edges.map((e) => ({ source: e.source, target: e.target, type: e.type })),
    }),
    [nodes, edges],
  );

  useEffect(() => {
    const timer = setTimeout(() => fgRef.current?.zoomToFit(450, 50), 400);
    return () => clearTimeout(timer);
  }, [data]);

  const focus = (n: any) => {
    setSelected(n);
    if (navigate && ["standard", "self", "referred", "refers_to_me", "sibling"].includes(n.group)) {
      router.push(`/standards/${encodeURIComponent(n.id)}`);
    }
  };

  const legendKeys = Array.from(new Set(nodes.map((n) => n.group))).filter((x) => COLORS[x]);

  return (
    <div className="relative overflow-hidden rounded-2xl border border-black/10 bg-white" style={{ height }}>
      <ForceGraph2D
        ref={fgRef}
        graphData={data}
        backgroundColor="#FFFFFF"
        nodeLabel={(n: any) => `${n.label}\n${n.title || ""}`}
        nodeColor={(n: any) => COLORS[n.group] || "#89919A"}
        nodeRelSize={5.5}
        nodeVal={(n: any) => (n.group === "self" ? 2.5 : 1)}
        linkDirectionalArrowLength={4}
        linkDirectionalArrowRelPos={1}
        linkLabel={(l: any) => l.type}
        linkColor={(l: any) => l.type === "REFERS_TO" ? "#B9C7D2" : "#D8D9D5"}
        linkWidth={(l: any) => l.type === "REFERS_TO" ? 1.4 : 1}
        onNodeClick={focus}
        cooldownTicks={100}
        d3AlphaDecay={0.035}
        d3VelocityDecay={0.28}
      />

      <div className="absolute left-3 top-3 rounded-xl border border-black/10 bg-white/90 px-3 py-2 text-xs backdrop-blur">
        <div className="font-medium text-black">Standards graph</div>
        <div className="mt-0.5 text-black/45">{nodes.length} nodes · {edges.length} links · click a standard to open it</div>
      </div>

      <div className="absolute bottom-3 left-3 flex max-w-[70%] flex-wrap gap-1.5 rounded-xl border border-black/10 bg-white/90 px-2.5 py-2 text-[10px] text-black/55 backdrop-blur">
        {legendKeys.map((k) => (
          <span key={k} className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: COLORS[k] }} />
            {String(k).replace(/_/g, " ")}
          </span>
        ))}
      </div>

      <div className="absolute right-3 top-3 flex gap-1.5">
        <button className="rounded-lg border border-black/10 bg-white/90 px-2.5 py-1.5 text-xs" onClick={() => fgRef.current?.zoomIn(1.4)}>
          +
        </button>
        <button className="rounded-lg border border-black/10 bg-white/90 px-2.5 py-1.5 text-xs" onClick={() => fgRef.current?.zoomOut(1.4)}>
          −
        </button>
        <button className="rounded-lg border border-black/10 bg-white/90 px-2.5 py-1.5 text-xs" onClick={() => fgRef.current?.zoomToFit(450, 50)}>
          Fit
        </button>
      </div>

      {selected && !navigate && (
        <div className="absolute right-3 bottom-3 w-72 rounded-xl border border-black/10 bg-white/95 p-3 text-xs shadow-sm">
          <div className="font-mono text-[var(--blue)]">{selected.label}</div>
          <div className="mt-1 text-sm font-medium">{selected.title || ""}</div>
          <div className="mt-1 text-black/45">{selected.group}</div>
        </div>
      )}
    </div>
  );
}
