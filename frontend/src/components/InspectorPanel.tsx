import { useState } from "react";
import { Activity, AlertTriangle, BookOpen, Terminal, Clock } from "lucide-react";
import type { AgentTraceEntry, CodeArtifact, PlanStep, RetrievedDoc } from "../types/aegis";
import { describeTraceEntry, humanizeWorkerName } from "../utils/traceLabels";
import { DiffViewer } from "./DiffViewer";

interface InspectorPanelProps {
  plan: PlanStep[];
  trace: AgentTraceEntry[];
  docs: RetrievedDoc[];
  artifacts: CodeArtifact[];
}

type TabKey = "activity" | "citations" | "sandbox";

export function InspectorPanel({ plan, trace, docs, artifacts }: InspectorPanelProps) {
  const [tab, setTab] = useState<TabKey>("activity");
  const [expandedChunkId, setExpandedChunkId] = useState<string | null>(null);
  const [showRawTrace, setShowRawTrace] = useState(false);

  const errorEntries = trace.filter((ev) => ev.status === "error");

  const tabClass = (active: boolean) =>
    `flex-1 flex items-center justify-center gap-1.5 px-3 py-2.5 text-xs font-medium border-b-2 transition-colors ${
      active
        ? "border-mocha text-espresso bg-paper"
        : "border-transparent text-taupe hover:text-espresso bg-latte"
    }`;

  return (
    <aside className="flex flex-col h-full border-t lg:border-t-0 lg:border-l border-borderSoft bg-cream">
      <div className="flex border-b border-borderSoft bg-latte">
        <button
          type="button"
          onClick={() => setTab("activity")}
          className={tabClass(tab === "activity")}
        >
          <Activity className="h-3.5 w-3.5" />
          Activity ({trace.length})
          {errorEntries.length > 0 && (
            <span className="ml-1 rounded bg-rustBg border border-rustBorder px-1.5 py-0.5 font-mono text-[11px] leading-none text-rustText">
              {errorEntries.length} err
            </span>
          )}
        </button>
        <button
          type="button"
          onClick={() => setTab("citations")}
          className={tabClass(tab === "citations")}
        >
          <BookOpen className="h-3.5 w-3.5" />
          Runbooks ({docs.length})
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

      <div className="flex-1 overflow-y-auto p-4 space-y-5">
        {tab === "activity" && (
          <>
            {errorEntries.length > 0 && (
              <section className="rounded border border-rustBorder bg-rustBg p-3 space-y-1.5">
                <div className="flex items-center gap-1.5 font-serif text-xs font-semibold uppercase tracking-wider text-rustText">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  Errors ({errorEntries.length})
                </div>
                <ul className="space-y-1.5 text-xs text-rustText">
                  {errorEntries.map((errEv, idx) => {
                    const errInfo = describeTraceEntry(errEv);
                    return (
                      <li key={`err-summary-${errEv.step}-${idx}`} className="leading-relaxed">
                        <span className="font-medium">{errInfo.headline}:</span>{" "}
                        <span className="break-words">{errInfo.plainDetail}</span>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}

            {plan.length > 0 && (
              <section className="space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="font-serif text-xs font-semibold uppercase tracking-wider text-cocoa">
                    Task Checklist
                  </h4>
                  <span className="font-mono text-[13px] text-taupe">
                    {plan.filter((s) => s.status === "done").length}/{plan.length} done
                  </span>
                </div>
                <div className="rounded border border-borderSoft bg-paper divide-y divide-borderSoft">
                  {plan.map((step, i) => {
                    const statusText = step.status ?? "pending";
                    const statusCls =
                      statusText === "done"
                        ? "text-sageText"
                        : statusText === "failed"
                          ? "text-rustText"
                          : statusText === "in_progress"
                            ? "text-ochreText"
                            : "text-taupe";

                    return (
                      <div key={`${step.step_id ?? i}-${i}`} className="px-3 py-2 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-mochaDark">
                            {humanizeWorkerName(step.worker)}
                          </span>
                          <span className={`font-mono text-[13px] ${statusCls}`}>{statusText}</span>
                        </div>
                        <p className="mt-0.5 text-cocoa leading-relaxed">{step.goal}</p>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            <section className="space-y-2">
              <div className="flex items-center justify-between">
                <h4 className="font-serif text-xs font-semibold uppercase tracking-wider text-cocoa">
                  Timeline
                </h4>
                {trace.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowRawTrace((v) => !v)}
                    className="text-[13px] text-mocha hover:text-mochaDark underline underline-offset-2"
                  >
                    {showRawTrace ? "Hide raw log" : "Show raw log"}
                  </button>
                )}
              </div>

              {trace.length === 0 ? (
                <p className="text-xs text-taupe leading-relaxed">
                  Each step—runbook search, log reads, Docker tests, and approval pauses—will log
                  here as it runs.
                </p>
              ) : (
                <ol className="rounded border border-borderSoft bg-paper divide-y divide-borderSoft">
                  {trace.map((ev, idx) => {
                    const info = describeTraceEntry(ev);
                    const actorCls =
                      ev.status === "error"
                        ? "text-rustText"
                        : ev.status === "interrupted"
                          ? "text-ochreText"
                          : "text-mocha";

                    const isErr = ev.status === "error";
                    return (
                      <li
                        key={`${ev.step}-${ev.agent}-${idx}`}
                        className={`p-3 text-xs space-y-1 ${
                          isErr ? "bg-rustBg/70 border-l-2 border-rustBorder" : ""
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <span className={`font-mono text-[13px] font-medium ${actorCls}`}>
                              {info.actor}
                            </span>
                            {isErr && (
                              <span className="rounded border border-rustBorder bg-paper px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-rustText">
                                error
                              </span>
                            )}
                          </div>
                          <span className="inline-flex items-center gap-1 font-mono text-[12px] text-taupe">
                            <Clock className="h-3 w-3" />
                            {Math.round(ev.duration_ms)}ms
                          </span>
                        </div>
                        <div className={`font-medium ${isErr ? "text-rustText" : "text-espresso"}`}>
                          {info.headline}
                        </div>
                        <p className={`leading-relaxed break-words ${isErr ? "text-rustText" : "text-cocoa"}`}>
                          {info.plainDetail}
                        </p>
                        {showRawTrace && (
                          <div className="pt-1 font-mono text-[12px] text-taupe">
                            step={ev.step} / node={ev.agent} / action={ev.action} / status=
                            {ev.status}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>
          </>
        )}

        {tab === "citations" && (
          <div className="space-y-3">
            <h4 className="font-serif text-xs font-semibold uppercase tracking-wider text-cocoa">
              Retrieved Runbooks &amp; Postmortems
            </h4>
            {docs.length === 0 ? (
              <p className="text-xs text-taupe leading-relaxed">
                No internal documents referenced yet. Run an incident prompt to inspect hybrid
                search citations here.
              </p>
            ) : (
              docs.map((doc) => {
                const expanded = expandedChunkId === doc.chunk_id;
                return (
                  <article
                    key={doc.chunk_id}
                    className="rounded border border-borderSoft bg-paper p-3.5 text-xs space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-mono font-medium text-mochaDark break-all">
                          {doc.filename}
                        </div>
                        <div className="text-[13px] text-taupe mt-0.5">{doc.section_header}</div>
                      </div>
                      <span className="font-mono text-[12px] uppercase text-taupe shrink-0">
                        {doc.doc_type}
                      </span>
                    </div>

                    <div className="flex flex-wrap gap-3 border-y border-borderSoft py-1 font-mono text-[12px] text-taupe">
                      {doc.rrf_score !== undefined && (
                        <span>RRF {doc.rrf_score.toFixed(4)}</span>
                      )}
                      {doc.dense_score !== null && doc.dense_score !== undefined && (
                        <span>Semantic {doc.dense_score.toFixed(3)}</span>
                      )}
                      {doc.bm25_score !== null && doc.bm25_score !== undefined && (
                        <span>Keyword {doc.bm25_score.toFixed(2)}</span>
                      )}
                    </div>

                    <p className="text-espresso whitespace-pre-wrap leading-relaxed">
                      {expanded ? (doc.content ?? doc.snippet) : (doc.snippet ?? doc.content)}
                    </p>

                    {doc.content && doc.content.length > 220 && (
                      <button
                        type="button"
                        onClick={() => setExpandedChunkId(expanded ? null : doc.chunk_id)}
                        className="text-[13px] font-medium text-mocha hover:text-mochaDark underline underline-offset-2"
                      >
                        {expanded ? "Collapse excerpt" : "Read full section"}
                      </button>
                    )}
                  </article>
                );
              })
            )}
          </div>
        )}

        {tab === "sandbox" && (
          <div className="space-y-4">
            <h4 className="font-serif text-xs font-semibold uppercase tracking-wider text-cocoa">
              Isolated Docker Sandbox Runs
            </h4>
            {artifacts.length === 0 ? (
              <p className="text-xs text-taupe leading-relaxed">
                No sandbox runs yet. When a code fix is tested inside Docker, its status, unified
                diff, and pytest output will appear here.
              </p>
            ) : (
              artifacts.map((art, idx) => {
                const passed = art.sandbox_status === "passed";
                return (
                  <article
                    key={`${art.target_path}-${idx}`}
                    className="rounded border border-borderSoft bg-paper p-3.5 text-xs space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-medium text-espresso break-all">
                        {art.target_path}
                      </span>
                      <span
                        className={`font-mono text-[13px] font-medium ${
                          passed ? "text-sageText" : "text-rustText"
                        }`}
                      >
                        {art.sandbox_status} (attempt {art.attempts})
                      </span>
                    </div>

                    {art.explanation && (
                      <p className="text-cocoa leading-relaxed">{art.explanation}</p>
                    )}

                    {art.unified_diff && (
                      <DiffViewer diffText={art.unified_diff} title="Proposed Unified Diff" />
                    )}

                    {(art.sandbox_stdout || art.sandbox_stderr) && (
                      <div className="space-y-1">
                        <div className="font-mono text-[12px] uppercase tracking-wide text-taupe">
                          Pytest Output ({Math.round(art.sandbox_duration_ms ?? 0)}ms)
                        </div>
                        <pre className="rounded border border-borderSoft bg-linen p-2.5 font-mono text-[13px] text-espresso overflow-x-auto max-h-48">
                          {[art.sandbox_stdout, art.sandbox_stderr].filter(Boolean).join("\n")}
                        </pre>
                      </div>
                    )}
                  </article>
                );
              })
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
