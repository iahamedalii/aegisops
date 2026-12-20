import { useState } from "react";
import { Activity, BookOpen, Terminal, CheckCircle2, AlertCircle, Clock } from "lucide-react";
import type { AgentTraceEntry, CodeArtifact, PlanStep, RetrievedDoc } from "../types/aegis";
import { DiffViewer } from "./DiffViewer";

interface InspectorPanelProps {
  plan: PlanStep[];
  trace: AgentTraceEntry[];
  docs: RetrievedDoc[];
  artifacts: CodeArtifact[];
}

type TabKey = "trace" | "citations" | "sandbox";

export function InspectorPanel({ plan, trace, docs, artifacts }: InspectorPanelProps) {
  const [tab, setTab] = useState<TabKey>("trace");
  const [expandedChunkId, setExpandedChunkId] = useState<string | null>(null);

  const tabClass = (active: boolean) =>
    `flex-1 flex items-center justify-center gap-1.5 px-3 py-2.5 text-xs font-medium border-b-2 transition ${
      active
        ? "border-cyan-400 text-cyan-300 bg-slate-900/60"
        : "border-transparent text-slate-400 hover:text-slate-200"
    }`;

  return (
    <aside className="flex flex-col h-full border-l border-borderc bg-panel/70">
      <div className="flex border-b border-borderc">
        <button type="button" onClick={() => setTab("trace")} className={tabClass(tab === "trace")}>
          <Activity className="h-3.5 w-3.5" />
          Trace ({trace.length})
        </button>
        <button
          type="button"
          onClick={() => setTab("citations")}
          className={tabClass(tab === "citations")}
        >
          <BookOpen className="h-3.5 w-3.5" />
          Citations ({docs.length})
        </button>
        <button
          type="button"
          onClick={() => setTab("sandbox")}
          className={tabClass(tab === "sandbox")}
        >
          <Terminal className="h-3.5 w-3.5" />
          Sandbox ({artifacts.length})
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {tab === "trace" && (
          <>
            {plan.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Supervisor Plan
                </h4>
                <div className="space-y-1.5">
                  {plan.map((step, i) => (
                    <div
                      key={`${step.step_id ?? i}-${i}`}
                      className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-cyan-300">
                          {step.worker ?? "worker"}
                        </span>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                          {step.status ?? "pending"}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-300">{step.goal}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-2">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Agent Execution Trace
              </h4>
              {trace.length === 0 ? (
                <p className="text-xs text-slate-500">
                  Run an incident triage prompt to stream live agent routing, MCP tool calls, and
                  latency metrics here.
                </p>
              ) : (
                <div className="space-y-2">
                  {trace.map((ev, idx) => (
                    <div
                      key={`${ev.step}-${ev.agent}-${idx}`}
                      className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[11px] text-cyan-300">
                            {ev.agent}
                          </span>
                          <span className="font-mono text-slate-200">{ev.action}</span>
                        </div>
                        <span className="flex items-center gap-1 text-[11px] text-slate-400">
                          <Clock className="h-3 w-3" />
                          {Math.round(ev.duration_ms)}ms
                        </span>
                      </div>
                      <p className="text-slate-400 break-words leading-relaxed">{ev.detail}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {tab === "citations" && (
          <div className="space-y-3">
            {docs.length === 0 ? (
              <p className="text-xs text-slate-500">
                No runbook or postmortem citations retrieved yet for this thread.
              </p>
            ) : (
              docs.map((doc) => {
                const expanded = expandedChunkId === doc.chunk_id;
                return (
                  <div
                    key={doc.chunk_id}
                    className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-mono font-semibold text-cyan-300">{doc.filename}</div>
                        <div className="text-[11px] text-slate-400">{doc.section_header}</div>
                      </div>
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">
                        {doc.doc_type}
                      </span>
                    </div>

                    <div className="flex flex-wrap gap-2 text-[10px] font-mono text-slate-400">
                      {doc.rrf_score !== undefined && (
                        <span>RRF: {doc.rrf_score.toFixed(4)}</span>
                      )}
                      {doc.dense_score !== null && doc.dense_score !== undefined && (
                        <span>Dense: {doc.dense_score.toFixed(3)}</span>
                      )}
                      {doc.bm25_score !== null && doc.bm25_score !== undefined && (
                        <span>BM25: {doc.bm25_score.toFixed(2)}</span>
                      )}
                    </div>

                    <p className="text-slate-300 whitespace-pre-wrap leading-relaxed">
                      {expanded ? (doc.content ?? doc.snippet) : (doc.snippet ?? doc.content)}
                    </p>

                    {doc.content && doc.content.length > 220 && (
                      <button
                        type="button"
                        onClick={() => setExpandedChunkId(expanded ? null : doc.chunk_id)}
                        className="text-[11px] text-cyan-400 hover:text-cyan-300"
                      >
                        {expanded ? "Show snippet" : "Inspect full chunk"}
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}

        {tab === "sandbox" && (
          <div className="space-y-4">
            {artifacts.length === 0 ? (
              <p className="text-xs text-slate-500">
                No Docker sandbox executions yet. Ask AegisOps to diagnose and fix a code bug to see
                isolated pytest verification results and diffs here.
              </p>
            ) : (
              artifacts.map((art, idx) => (
                <div
                  key={`${art.target_path}-${idx}`}
                  className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-slate-100">
                      {art.target_path}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        art.sandbox_status === "passed"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-rose-500/20 text-rose-300"
                      }`}
                    >
                      {art.sandbox_status === "passed" ? (
                        <CheckCircle2 className="h-3 w-3" />
                      ) : (
                        <AlertCircle className="h-3 w-3" />
                      )}
                      {art.sandbox_status} (attempt {art.attempts})
                    </span>
                  </div>

                  {art.explanation && <p className="text-slate-300">{art.explanation}</p>}

                  {art.unified_diff && <DiffViewer diffText={art.unified_diff} title="Code Diff" />}

                  {(art.sandbox_stdout || art.sandbox_stderr) && (
                    <div className="space-y-1">
                      <div className="text-[10px] font-mono uppercase text-slate-400">
                        Docker Sandbox Output ({Math.round(art.sandbox_duration_ms ?? 0)}ms)
                      </div>
                      <pre className="rounded bg-black/70 p-2.5 text-[11px] text-slate-300 overflow-x-auto max-h-48">
                        {[art.sandbox_stdout, art.sandbox_stderr].filter(Boolean).join("\n")}
                      </pre>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
