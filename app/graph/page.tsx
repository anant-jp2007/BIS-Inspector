"use client";
import { useEffect, useState } from "react";
import {
  getDepartments, getDepartmentGraph, getCommitteeGraph, getClassificationGraph,
} from "@/lib/api";
import Graph from "@/components/Graph";

type Mode = "departments" | "classification" | "none";

export default function GraphExplorer() {
  const [depts, setDepts] = useState<any[]>([]);
  const [mode, setMode] = useState<Mode>("departments");
  const [graph, setGraph] = useState<{ nodes: any[]; edges: any[] } | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [committeeList, setCommitteeList] = useState<string[]>([]);
  const [selectedDept, setSelectedDept] = useState<string | null>(null);
  const [selectedCommittee, setSelectedCommittee] = useState<string | null>(null);

  useEffect(() => {
    getDepartments().then(setDepts).catch((e) => setErr(e.message));
    loadClassification();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function loadClassification() {
    setLoading(true); setErr(null);
    try {
      setGraph(await getClassificationGraph());
      setMode("classification");
      setCommitteeList([]);
      setSelectedDept(null);
      setSelectedCommittee(null);
    } catch (e: any) { setErr(e.message); }
    setLoading(false);
  }

  async function loadDepartment(alias: string) {
    setLoading(true); setErr(null);
    try {
      const g = await getDepartmentGraph(alias);
      setGraph(g);
      setMode("departments");
      setSelectedDept(alias);
      setSelectedCommittee(null);
      const committees = g.nodes.filter((n) => n.group === "committee").map((n) => n.id);
      setCommitteeList(committees);
    } catch (e: any) { setErr(e.message); }
    setLoading(false);
  }

  async function loadCommittee(code: string) {
    setLoading(true); setErr(null);
    try {
      setGraph(await getCommitteeGraph(code));
      setSelectedCommittee(code);
    } catch (e: any) { setErr(e.message); }
    setLoading(false);
  }

  return (
    <div>
      <header className="mb-8 border-b border-[#171A1C]/15 pb-6">
        <h1 className="font-serif text-3xl tracking-tight">Graph explorer</h1>
        <p className="mt-2 max-w-xl text-sm text-[#171A1C]/65">
          Click any node to open its standard page. Switch between classification,
          department, and committee views below.
        </p>
      </header>

      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={loadClassification}
          className={`border px-3 py-1.5 text-sm ${
            mode === "classification"
              ? "border-[#2B4C6F] text-[#2B4C6F]"
              : "border-[#171A1C]/25 text-[#171A1C]/70 hover:border-[#171A1C]/40"
          }`}
        >
          Classification tree
        </button>

        <select
          value={selectedDept || ""}
          onChange={(e) => e.target.value && loadDepartment(e.target.value)}
          className="border border-[#171A1C]/25 bg-white px-2 py-1.5 text-sm"
        >
          <option value="">Department…</option>
          {depts.map((d) => (
            <option key={d.alias} value={d.alias}>
              {d.alias} — {d.name} ({d.standards})
            </option>
          ))}
        </select>

        {committeeList.length > 0 && (
          <select
            value={selectedCommittee || ""}
            onChange={(e) => e.target.value && loadCommittee(e.target.value)}
            className="border border-[#171A1C]/25 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">Committee…</option>
            {committeeList.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        )}

        {loading && <span className="text-xs text-[#171A1C]/45">Loading…</span>}
      </div>

      {err && (
        <p className="mt-4 border-l-2 border-[#A6291F] pl-3 text-sm text-[#A6291F]">{err}</p>
      )}

      {graph && graph.nodes.length > 0 && (
        <div className="mt-6">
          <Graph nodes={graph.nodes} edges={graph.edges} height={680} />
        </div>
      )}

      {graph && graph.nodes.length === 0 && (
        <p className="mt-8 text-sm text-[#171A1C]/45">No nodes to display.</p>
      )}
    </div>
  );
}