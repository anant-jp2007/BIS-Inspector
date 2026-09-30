"use client";
import { useCallback, useRef, useState } from "react";
import Link from "next/link";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const MAX_MB = 25;
const TIMEOUT_MS = 120_000;

type Report = {
  filename: string;
  pages: number;
  warning?: string | null;
  summary: {
    total_mentioned: number;
    known_standards: number;
    missing_count: number;
    ambiguities: number;
  };
  mentioned_standards: { is_number: string; occurrences: number; in_graph: boolean; graph_id?: string }[];
  missing_standards: { is_number: string; confidence: number; matched_section: string }[];
  ambiguities: string[];
  requirements: string[];
};

export default function TenderPage() {
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [status, setStatus] = useState<"idle" | "analyzing" | "error">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pick(f: File | null | undefined) {
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".pdf")) {
      setStatus("error");
      setErrorMsg("Only PDF files are accepted.");
      return;
    }
    if (f.size > MAX_MB * 1024 * 1024) {
      setStatus("error");
      setErrorMsg(`This file is ${(f.size / 1024 / 1024).toFixed(1)} MB — the limit is ${MAX_MB} MB.`);
      return;
    }
    setFile(f);
    setStatus("idle");
    setErrorMsg(null);
    setReport(null);
  }

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files?.[0]);
  }, []);

  async function analyze() {
    if (!file) return;
    setStatus("analyzing");
    setErrorMsg(null);
    setReport(null);

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);

    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetch(`${API}/tender/analyze`, {
        method: "POST",
        body: fd,
        signal: controller.signal,
      });
      clearTimeout(timeout);

      if (!res.ok) {
        let detail = "";
        try {
          const body = await res.json();
          detail = body.detail || body.error || JSON.stringify(body);
        } catch {
          detail = await res.text();
        }
        throw new Error(detail || `Request failed with status ${res.status}`);
      }
      setReport(await res.json());
      setStatus("idle");
    } catch (e: any) {
      clearTimeout(timeout);
      setStatus("error");
      if (e.name === "AbortError") {
        setErrorMsg(
          "The analysis is taking longer than expected and was stopped. The backend may be under load or a dependency (Qdrant/Memgraph/LLM) may be unreachable — check its logs."
        );
      } else if (e instanceof TypeError) {
        setErrorMsg(`Couldn't reach the API at ${API}. Is the backend running and is NEXT_PUBLIC_API_URL set correctly?`);
      } else {
        setErrorMsg(e.message || "Something went wrong during analysis.");
      }
    }
  }

  return (
    <div className="min-h-screen bg-[#F6F6F2] text-[#171A1C]">
      <div className="mx-auto max-w-3xl px-6 py-14">
        <header className="mb-10 border-b border-[#171A1C]/15 pb-6">
          <h1 className="font-serif text-3xl tracking-tight">Tender analysis</h1>
          <p className="mt-2 max-w-md text-sm leading-relaxed text-[#171A1C]/65">
            Upload a tender PDF. It's checked against the BIS standards graph for
            referenced, missing, and ambiguous requirements.
          </p>
        </header>

        {/* Upload zone */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          onClick={() => inputRef.current?.click()}
          className={`cursor-pointer rounded-sm border border-dashed px-6 py-10 text-center transition-colors
            ${dragging ? "border-[#2B4C6F] bg-[#2B4C6F]/[0.04]" : "border-[#171A1C]/25 hover:border-[#171A1C]/40"}`}
        >
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf"
            className="hidden"
            onChange={(e) => pick(e.target.files?.[0])}
          />
          {file ? (
            <div>
              <p className="font-mono text-sm">{file.name}</p>
              <p className="mt-1 text-xs text-[#171A1C]/50">
                {(file.size / 1024 / 1024).toFixed(2)} MB — click or drop to replace
              </p>
            </div>
          ) : (
            <div>
              <p className="text-sm">Drop a tender PDF here, or click to browse</p>
              <p className="mt-1 text-xs text-[#171A1C]/50">PDF only, up to {MAX_MB} MB</p>
            </div>
          )}
        </div>

        <div className="mt-5 flex items-center gap-4">
          <button
            onClick={analyze}
            disabled={!file || status === "analyzing"}
            className="bg-[#2B4C6F] px-5 py-2.5 text-sm text-white transition-opacity disabled:opacity-40"
          >
            {status === "analyzing" ? "Analyzing…" : "Analyze tender"}
          </button>
          {status === "analyzing" && (
            <span className="text-xs text-[#171A1C]/50">
              Extracting text, then checking requirements and standards — this can take up to a minute.
            </span>
          )}
        </div>

        {status === "error" && errorMsg && (
          <p className="mt-4 border-l-2 border-[#A6291F] pl-3 text-sm text-[#A6291F]">
            {errorMsg}
          </p>
        )}

        {report && (
          <div className="mt-12 space-y-10">
            {report.warning && (
              <p className="border-l-2 border-[#B5690E] pl-3 text-xs text-[#B5690E]">
                {report.warning}
              </p>
            )}

            {/* Ledger-style stat strip */}
            <div className="grid grid-cols-4 divide-x divide-[#171A1C]/15 border-y border-[#171A1C]/15 py-4">
              <Stat label="Referenced" value={report.summary.total_mentioned} />
              <Stat label="In database" value={report.summary.known_standards} />
              <Stat label="Missing" value={report.summary.missing_count} accent="text-[#B5690E]" />
              <Stat label="Ambiguous" value={report.summary.ambiguities} accent="text-[#A6291F]" />
            </div>

            <Section title="Referenced standards">
              {report.mentioned_standards.length === 0 ? (
                <Empty text="No IS numbers were detected in the document." />
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-[#171A1C]/50">
                    <tr>
                      <th className="pb-2 font-normal">IS number</th>
                      <th className="pb-2 font-normal">Occurrences</th>
                      <th className="pb-2 font-normal">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.mentioned_standards.map((s) => (
                      <tr key={s.is_number} className="border-t border-[#171A1C]/10">
                        <td className="py-2">
                          {s.in_graph ? (
                            <Link
                              href={`/standards/${encodeURIComponent(s.graph_id!)}`}
                              className="font-mono text-[#2B4C6F] underline decoration-[#2B4C6F]/30 underline-offset-2"
                            >
                              {s.is_number}
                            </Link>
                          ) : (
                            <span className="font-mono">{s.is_number}</span>
                          )}
                        </td>
                        <td className="py-2 font-mono text-xs">{s.occurrences}</td>
                        <td className="py-2 text-xs">
                          {s.in_graph ? (
                            <span className="text-[#2E6B4F]">in BIS database</span>
                          ) : (
                            <span className="text-[#171A1C]/40">not in database</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Section>

            <Section title={`Missing standards (${report.missing_standards.length})`}>
              {report.missing_standards.length === 0 ? (
                <Empty text="No gaps detected." />
              ) : (
                <ul className="space-y-3">
                  {report.missing_standards.map((r) => (
                    <li key={r.is_number} className="border border-[#171A1C]/15 px-4 py-3">
                      <div className="flex items-center justify-between">
                        <Link
                          href={`/standards/${encodeURIComponent(r.is_number)}`}
                          className="font-mono text-[#2B4C6F] underline decoration-[#2B4C6F]/30 underline-offset-2"
                        >
                          {r.is_number}
                        </Link>
                        <span className="font-mono text-xs text-[#B5690E]">
                          confidence {r.confidence}
                        </span>
                      </div>
                      <div className="mt-1 text-xs text-[#171A1C]/50">
                        Suggested from: {r.matched_section}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Section>

            <Section title={`Ambiguities (${report.ambiguities.length})`}>
              {report.ambiguities.length === 0 ? (
                <Empty text="None flagged." />
              ) : (
                <ul className="space-y-2 text-sm">
                  {report.ambiguities.map((a, i) => (
                    <li key={i} className="border-l-2 border-[#A6291F]/40 pl-3">{a}</li>
                  ))}
                </ul>
              )}
            </Section>

            <Section title={`Extracted requirements (${report.requirements.length})`}>
              {report.requirements.length === 0 ? (
                <Empty text="None extracted." />
              ) : (
                <ol className="space-y-2 text-sm">
                  {report.requirements.map((r, i) => (
                    <li key={i} className="flex gap-3">
                      <span className="font-mono text-xs text-[#171A1C]/40">{String(i + 1).padStart(2, "0")}</span>
                      <span>{r}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Section>
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, accent = "" }: { label: string; value: number; accent?: string }) {
  return (
    <div className="px-4 first:pl-0">
      <div className="text-xs text-[#171A1C]/50">{label}</div>
      <div className={`font-mono text-2xl ${accent}`}>{value}</div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-3 text-sm font-medium">{title}</h2>
      {children}
    </section>
  );
}

function Empty({ text }: { text: string }) {
  return <p className="text-sm text-[#171A1C]/45">{text}</p>;
}