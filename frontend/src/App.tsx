import { FormEvent, useEffect, useRef, useState } from "react";
import { ArrowRight, CornerDownLeft, Download, RotateCcw } from "lucide-react";
import {
  fetchSystemOverview,
  streamApprovalDecision,
  streamOrchestratorRun,
} from "./api/client";
import { ApprovalCard } from "./components/ApprovalCard";
import { InspectorPanel } from "./components/InspectorPanel";
import { MarkdownContent } from "./components/MarkdownContent";
import { WorkflowStrip } from "./components/WorkflowStrip";
import type {
  AgentTraceEntry,
  ChatMessage,
  CodeArtifact,
  PendingApproval,
  PlanStep,
  RetrievedDoc,
  StreamEventPayload,
  SystemOverview,
} from "./types/aegis";
import { describeTraceEntry } from "./utils/traceLabels";

const DEMO_SCENARIOS = [
  {
    tag: "Runbooks + Logs",
    title: "Checkout 502 Triage",
    summary: "Cross-checks checkout-api error logs against past postmortems with exact citations.",
    prompt:
      "Investigate why checkout-api is returning HTTP 502 errors: check our internal runbooks/postmortems and checkout-api ERROR logs, then summarize the root cause with exact citations.",
  },
  {
    tag: "Sandbox + Approval",
    title: "Fix Retry Storm Bug",
    summary:
      "Inspects payment_client.py, verifies a fix via Docker pytest, then pauses for your approval.",
    prompt:
      "Inspect services/checkout_api/payment_client.py, fix the zero-delay retry bug in calculate_backoff_seconds, verify the fix with pytest inside the Docker sandbox, and propose applying the patch for my approval.",
  },
  {
    tag: "Database Triage",
    title: "Postgres Pool Exhaustion",
    summary:
      "Reads orders-db logs and pulls exact SQL mitigation commands from the PostgreSQL runbook.",
    prompt:
      "Check orders-db error logs and our PostgreSQL runbook to diagnose the connection pool exhaustion incident and provide immediate triage SQL commands with citations.",
  },
];

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function downloadMarkdownReport(threadId: string, content: string) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `aegisops-report-${threadId}.md`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export default function App() {
  const [overview, setOverview] = useState<SystemOverview | null>(null);
  const [threadId, setThreadId] = useState<string>(() => `aegis-${makeId()}`);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [liveStatus, setLiveStatus] = useState<string>("");
  const [hasCompleted, setHasCompleted] = useState(false);

  const [plan, setPlan] = useState<PlanStep[]>([]);
  const [trace, setTrace] = useState<AgentTraceEntry[]>([]);
  const [docs, setDocs] = useState<RetrievedDoc[]>([]);
  const [artifacts, setArtifacts] = useState<CodeArtifact[]>([]);
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const lastEventAtRef = useRef<number>(Date.now());
  const lastLiveStatusRef = useRef<string>("");

  useEffect(() => {
    fetchSystemOverview()
      .then(setOverview)
      .catch(() => setOverview(null));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingApproval, liveStatus]);

  function handleNewSession() {
    if (isStreaming) return;
    setThreadId(`aegis-${makeId()}`);
    setMessages([]);
    setPlan([]);
    setTrace([]);
    setDocs([]);
    setArtifacts([]);
    setPendingApproval(null);
    setLiveStatus("");
    setHasCompleted(false);
  }

  function updateLiveStatus(text: string) {
    lastLiveStatusRef.current = text;
    setLiveStatus(text);
  }

  function recordRunError(action: string, message: string) {
    const elapsedMs = Math.max(0, Date.now() - lastEventAtRef.current);
    const activeStage = lastLiveStatusRef.current;
    const contextDetail = activeStage
      ? `${message} (interrupted during: ${activeStage})`
      : message;

    setTrace((prev) => [
      ...prev,
      {
        step: (prev[prev.length - 1]?.step ?? 0) + 1,
        agent: "system",
        action,
        status: "error",
        duration_ms: elapsedMs,
        detail: contextDetail,
      },
    ]);

    setPlan((prev) => {
      if (prev.length === 0) return prev;
      let marked = false;
      return prev.map((step) => {
        if (!marked && (step.status === "in_progress" || step.status === "pending" || !step.status)) {
          marked = true;
          return { ...step, status: "failed" };
        }
        return step;
      });
    });
  }

  function applyStreamEvent(ev: StreamEventPayload) {
    if (ev.event === "started") {
      lastEventAtRef.current = Date.now();
      updateLiveStatus("Coordinator is planning steps...");
      return;
    }

    if (ev.event === "node_update") {
      lastEventAtRef.current = Date.now();
      if (ev.latest_trace) {
        const entry = ev.latest_trace;
        const friendly = describeTraceEntry(entry);
        setTrace((prev) => [...prev, entry]);
        updateLiveStatus(`${friendly.actor}: ${friendly.headline}`);
      }
      if (ev.plan && ev.plan.length > 0) setPlan(ev.plan);
      if (ev.retrieved_docs) setDocs(ev.retrieved_docs);
      if (ev.code_artifacts) setArtifacts(ev.code_artifacts);
      if (ev.pending_approval !== undefined) setPendingApproval(ev.pending_approval);
      return;
    }

    if ((ev.event === "completed" || ev.event === "interrupted") && ev.data) {
      lastEventAtRef.current = Date.now();
      const turn = ev.data;
      setPlan(turn.plan);
      setTrace(turn.agent_trace);
      setDocs(turn.retrieved_docs);
      setArtifacts(turn.code_artifacts);
      setPendingApproval(turn.pending_approval);
      updateLiveStatus("");

      if (turn.status === "completed" && turn.final_response) {
        setHasCompleted(true);
        setMessages((prev) => [
          ...prev,
          {
            id: makeId(),
            role: "assistant",
            content: turn.final_response,
            timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            status: "completed",
          },
        ]);
      } else if (turn.status === "interrupted" && turn.pending_approval) {
        setMessages((prev) => [
          ...prev,
          {
            id: makeId(),
            role: "system",
            content: `Paused before running "${turn.pending_approval?.tool_name}". Review the diff below and click Approve & Apply or Reject.`,
            timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            status: "interrupted",
          },
        ]);
      }
      return;
    }

    if (ev.event === "error") {
      const errDetail = ev.detail ?? "Unexpected orchestrator failure.";
      recordRunError("stream_error", errDetail);
      updateLiveStatus("");
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "system",
          content: `Error: ${errDetail}`,
          timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          status: "error",
        },
      ]);
    }
  }

  async function submitPrompt(promptText: string) {
    const trimmed = promptText.trim();
    if (!trimmed || isStreaming) return;

    setHasCompleted(false);
    setMessages((prev) => [
      ...prev,
      {
        id: makeId(),
        role: "user",
        content: trimmed,
        timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      },
    ]);
    setInput("");
    setIsStreaming(true);
    lastEventAtRef.current = Date.now();
    updateLiveStatus("Connecting to AegisOps backend...");

    try {
      await streamOrchestratorRun(
        { thread_id: threadId, message: trimmed },
        applyStreamEvent,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      recordRunError("network_error", msg);
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "system",
          content: `Request failed: ${msg}`,
          timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          status: "error",
        },
      ]);
    } finally {
      setIsStreaming(false);
      updateLiveStatus("");
    }
  }

  async function handleApprovalDecision(approved: boolean, comment: string) {
    if (isStreaming || !pendingApproval) return;
    setIsStreaming(true);
    lastEventAtRef.current = Date.now();
    updateLiveStatus(
      approved
        ? `Applying approved "${pendingApproval.tool_name}"...`
        : `Recording rejection for "${pendingApproval.tool_name}"...`,
    );

    setMessages((prev) => [
      ...prev,
      {
        id: makeId(),
        role: "user",
        content: approved
          ? `Approved "${pendingApproval.tool_name}"${comment ? ` — ${comment}` : ""}`
          : `Rejected "${pendingApproval.tool_name}"${comment ? ` — ${comment}` : ""}`,
        timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      },
    ]);

    try {
      await streamApprovalDecision(
        { thread_id: threadId, approved, comment },
        applyStreamEvent,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      recordRunError("approval_error", msg);
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "system",
          content: `Approval resume failed: ${msg}`,
          timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          status: "error",
        },
      ]);
    } finally {
      setIsStreaming(false);
      updateLiveStatus("");
    }
  }

  function onSubmitForm(e: FormEvent) {
    e.preventDefault();
    void submitPrompt(input);
  }

  const totalTools = overview?.mcp_tools.length ?? 0;
  const dbReady = overview?.checks.postgres?.status === "ok";

  return (
    <div className="flex flex-col h-screen bg-cream text-espresso">
      {/* Clean Vintage Editorial Masthead */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-borderStrong bg-paper px-5 py-3">
        <div className="flex items-baseline gap-3">
          <h1 className="font-serif text-xl font-semibold tracking-tight text-espresso">
            AegisOps
          </h1>
          <span className="text-xs text-cocoa">Engineering &amp; Incident Ledger</span>
          <span className="hidden sm:inline font-mono text-[13px] text-taupe">· {threadId}</span>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="hidden md:flex items-center gap-2 font-mono text-[13px] text-cocoa">
            <span>{overview?.models.chat_model ?? "ollama"}</span>
            <span className="text-borderStrong">/</span>
            <span>pgvector {dbReady ? "ready" : "connecting"}</span>
            <span className="text-borderStrong">/</span>
            <span>{totalTools} MCP tools</span>
          </div>

          <button
            type="button"
            onClick={handleNewSession}
            disabled={isStreaming}
            className="inline-flex items-center gap-1.5 rounded border border-borderStrong bg-cream px-3 py-1.5 text-xs font-medium text-espresso hover:bg-latte disabled:opacity-50 transition-colors"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            New Session
          </button>
        </div>
      </header>

      {/* Single-Line Connected Arrow Progress Rail */}
      <WorkflowStrip
        trace={trace}
        isStreaming={isStreaming}
        liveStatus={liveStatus}
        pendingApproval={pendingApproval}
        hasCompleted={hasCompleted}
      />

      {/* Main Split Workspace */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 min-h-0">
        {/* Left Conversation & Review Column */}
        <main className="lg:col-span-7 xl:col-span-8 flex flex-col min-h-0 bg-cream">
          <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
            {messages.length === 0 && (
              <div className="max-w-3xl mx-auto pt-4 space-y-7">
                <div className="space-y-2">
                  <div className="font-mono text-[13px] uppercase tracking-wider text-mocha">
                    Local Multi-Agent Workbench
                  </div>
                  <h2 className="font-serif text-2xl font-semibold text-espresso leading-snug">
                    Investigate incidents, verify fixes in Docker, and approve changes safely.
                  </h2>
                </div>

                {/* Primary Interactive Guided Scenarios */}
                <div className="space-y-2.5">
                  <div className="font-serif text-xs font-semibold uppercase tracking-wider text-cocoa">
                    Try a Guided Scenario
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    {DEMO_SCENARIOS.map((demo) => (
                      <button
                        key={demo.title}
                        type="button"
                        disabled={isStreaming}
                        onClick={() => void submitPrompt(demo.prompt)}
                        className="group text-left flex flex-col justify-between rounded border border-borderStrong bg-paper hover:border-mocha hover:bg-linen p-4 transition-colors space-y-3"
                      >
                        <div className="space-y-1.5">
                          <div className="font-mono text-[12px] uppercase tracking-wide text-taupe">
                            {demo.tag}
                          </div>
                          <div className="font-serif text-base font-semibold text-espresso">
                            {demo.title}
                          </div>
                          <p className="text-xs text-cocoa leading-relaxed">{demo.summary}</p>
                        </div>
                        <div className="inline-flex items-center gap-1 text-xs font-medium text-mocha group-hover:text-mochaDark">
                          Run scenario
                          <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Flat, Non-Clickable Process Legend (clearly informational, not buttons) */}
                <div className="border-t border-borderSoft pt-4 space-y-2">
                  <div className="font-mono text-[12px] uppercase tracking-wider text-taupe">
                    How each run works
                  </div>
                  <div className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-3 text-xs text-cocoa">
                    <span>
                      <strong className="text-espresso">1. Search &amp; Inspect</strong> — reads
                      cited runbooks, logs, and code
                    </span>
                    <ArrowRight className="hidden sm:inline h-3.5 w-3.5 text-mocha shrink-0" />
                    <span>
                      <strong className="text-espresso">2. Verify in Sandbox</strong> — tests fixes
                      with pytest in offline Docker
                    </span>
                    <ArrowRight className="hidden sm:inline h-3.5 w-3.5 text-mocha shrink-0" />
                    <span>
                      <strong className="text-espresso">3. Review &amp; Approve</strong> — pauses
                      with a diff before writing files
                    </span>
                  </div>
                </div>
              </div>
            )}

            {messages.map((msg) => {
              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-2xl rounded border border-mochaDark bg-mocha px-4 py-3 text-paper">
                      <div className="text-[12px] font-mono uppercase tracking-wider text-parchment mb-1">
                        You · {msg.timestamp}
                      </div>
                      <p className="text-sm leading-relaxed whitespace-pre-wrap">{msg.content}</p>
                    </div>
                  </div>
                );
              }

              if (msg.role === "system") {
                const isErr = msg.status === "error";
                return (
                  <div
                    key={msg.id}
                    className={`rounded border px-4 py-2.5 text-xs leading-relaxed ${
                      isErr
                        ? "border-rustBorder bg-rustBg text-rustText"
                        : "border-ochreBorder bg-ochreBg text-ochreText"
                    }`}
                  >
                    <span className="font-mono mr-2 opacity-75">{msg.timestamp}</span>
                    {msg.content}
                  </div>
                );
              }

              return (
                <article
                  key={msg.id}
                  className="max-w-3xl rounded border border-borderStrong bg-paper px-5 py-4"
                >
                  <div className="flex items-center justify-between gap-3 border-b border-borderSoft pb-2.5 mb-3">
                    <div className="flex items-baseline gap-2.5">
                      <span className="font-serif text-sm font-semibold text-mochaDark">
                        AegisOps Report
                      </span>
                      <span className="font-mono text-[13px] text-taupe">{msg.timestamp}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => downloadMarkdownReport(threadId, msg.content)}
                      className="inline-flex items-center gap-1.5 rounded border border-borderStrong bg-cream px-2.5 py-1 text-[13px] font-medium text-espresso hover:bg-latte transition-colors"
                    >
                      <Download className="h-3 w-3" />
                      Download .md
                    </button>
                  </div>
                  <MarkdownContent content={msg.content} />
                </article>
              );
            })}

            {pendingApproval && (
              <ApprovalCard
                approval={pendingApproval}
                disabled={isStreaming}
                onDecide={(approved, comment) => void handleApprovalDecision(approved, comment)}
              />
            )}

            <div ref={bottomRef} />
          </div>

          {/* Prompt Composer */}
          <form
            onSubmit={onSubmitForm}
            className="border-t border-borderStrong bg-paper px-5 py-3.5"
          >
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={isStreaming || Boolean(pendingApproval)}
                placeholder={
                  pendingApproval
                    ? "Approve or reject the pending change above to resume..."
                    : "Describe an incident, ask about a runbook, or request a sandbox-tested fix..."
                }
                className="flex-1 rounded border border-borderStrong bg-cream px-3.5 py-2.5 text-sm text-espresso placeholder-taupe focus:border-mocha focus:bg-paper focus:outline-none disabled:opacity-50"
              />
              <button
                type="submit"
                disabled={isStreaming || !input.trim() || Boolean(pendingApproval)}
                className="inline-flex items-center gap-1.5 rounded border border-mochaDark bg-mocha px-4 py-2.5 text-sm font-medium text-paper hover:bg-mochaDark disabled:opacity-50 transition-colors"
              >
                <CornerDownLeft className="h-4 w-4" />
                Run
              </button>
            </div>
          </form>
        </main>

        {/* Right Organized Inspector Panel */}
        <div className="lg:col-span-5 xl:col-span-4 min-h-0 h-[44vh] lg:h-auto">
          <InspectorPanel plan={plan} trace={trace} docs={docs} artifacts={artifacts} />
        </div>
      </div>
    </div>
  );
}
