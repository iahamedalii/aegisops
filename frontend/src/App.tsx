import { FormEvent, useEffect, useRef, useState } from "react";
import {
  Bot,
  Cpu,
  Database,
  Loader2,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  User,
  Wrench,
} from "lucide-react";
import {
  fetchSystemOverview,
  streamApprovalDecision,
  streamOrchestratorRun,
} from "./api/client";
import { ApprovalCard } from "./components/ApprovalCard";
import { InspectorPanel } from "./components/InspectorPanel";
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

const DEMO_PROMPTS = [
  {
    label: "Checkout 502 Triage",
    prompt:
      "Investigate why checkout-api is returning HTTP 502 errors: check our internal runbooks/postmortems and checkout-api ERROR logs, then summarize the root cause with exact citations.",
  },
  {
    label: "Fix Retry Bug (Sandbox + HITL)",
    prompt:
      "Inspect services/checkout_api/payment_client.py, fix the zero-delay retry bug in calculate_backoff_seconds, verify the fix with pytest inside the Docker sandbox, and propose applying the patch for my approval.",
  },
  {
    label: "Postgres Pool Exhaustion",
    prompt:
      "Check orders-db error logs and our PostgreSQL runbook to diagnose the connection pool exhaustion incident and provide immediate triage SQL commands with citations.",
  },
];

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function App() {
  const [overview, setOverview] = useState<SystemOverview | null>(null);
  const [threadId, setThreadId] = useState<string>(() => `aegis-${makeId()}`);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [liveStatus, setLiveStatus] = useState<string>("");

  const [plan, setPlan] = useState<PlanStep[]>([]);
  const [trace, setTrace] = useState<AgentTraceEntry[]>([]);
  const [docs, setDocs] = useState<RetrievedDoc[]>([]);
  const [artifacts, setArtifacts] = useState<CodeArtifact[]>([]);
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);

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
  }

  function applyStreamEvent(ev: StreamEventPayload) {
    if (ev.event === "started") {
      setLiveStatus("Planner analyzing request...");
      return;
    }

    if (ev.event === "node_update") {
      if (ev.latest_trace) {
        const entry = ev.latest_trace;
        setTrace((prev) => [...prev, entry]);
        setLiveStatus(`[${entry.agent}] ${entry.action} (${Math.round(entry.duration_ms)}ms)`);
      } else if (ev.node) {
        setLiveStatus(`Completed node: ${ev.node}`);
      }
      if (ev.plan && ev.plan.length > 0) setPlan(ev.plan);
      if (ev.retrieved_docs) setDocs(ev.retrieved_docs);
      if (ev.code_artifacts) setArtifacts(ev.code_artifacts);
      if (ev.pending_approval !== undefined) setPendingApproval(ev.pending_approval);
      return;
    }

    if ((ev.event === "completed" || ev.event === "interrupted") && ev.data) {
      const turn = ev.data;
      setPlan(turn.plan);
      setTrace(turn.agent_trace);
      setDocs(turn.retrieved_docs);
      setArtifacts(turn.code_artifacts);
      setPendingApproval(turn.pending_approval);
      setLiveStatus("");

      if (turn.status === "completed" && turn.final_response) {
        setMessages((prev) => [
          ...prev,
          {
            id: makeId(),
            role: "assistant",
            content: turn.final_response,
            timestamp: new Date().toLocaleTimeString(),
            status: "completed",
          },
        ]);
      } else if (turn.status === "interrupted" && turn.pending_approval) {
        setMessages((prev) => [
          ...prev,
          {
            id: makeId(),
            role: "system",
            content: `Execution paused before destructive tool "${turn.pending_approval?.tool_name}". Review the diff below and Approve or Reject to continue.`,
            timestamp: new Date().toLocaleTimeString(),
            status: "interrupted",
          },
        ]);
      }
      return;
    }

    if (ev.event === "error") {
      setLiveStatus("");
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "system",
          content: `Orchestrator error: ${ev.detail ?? "Unknown error"}`,
          timestamp: new Date().toLocaleTimeString(),
          status: "error",
        },
      ]);
    }
  }

  async function submitPrompt(promptText: string) {
    const trimmed = promptText.trim();
    if (!trimmed || isStreaming) return;

    setMessages((prev) => [
      ...prev,
      {
        id: makeId(),
        role: "user",
        content: trimmed,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);
    setInput("");
    setIsStreaming(true);
    setLiveStatus("Connecting to AegisOps orchestrator...");

    try {
      await streamOrchestratorRun(
        { thread_id: threadId, message: trimmed },
        applyStreamEvent,
      );
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "system",
          content: `Request failed: ${err instanceof Error ? err.message : String(err)}`,
          timestamp: new Date().toLocaleTimeString(),
          status: "error",
        },
      ]);
    } finally {
      setIsStreaming(false);
      setLiveStatus("");
    }
  }

  async function handleApprovalDecision(approved: boolean, comment: string) {
    if (isStreaming || !pendingApproval) return;
    setIsStreaming(true);
    setLiveStatus(
      approved ? "Resuming checkpoint & executing approved tool..." : "Recording rejection...",
    );

    setMessages((prev) => [
      ...prev,
      {
        id: makeId(),
        role: "user",
        content: approved
          ? `Approved "${pendingApproval.tool_name}"${comment ? ` — ${comment}` : ""}`
          : `Rejected "${pendingApproval.tool_name}"${comment ? ` — ${comment}` : ""}`,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);

    try {
      await streamApprovalDecision(
        { thread_id: threadId, approved, comment },
        applyStreamEvent,
      );
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: makeId(),
          role: "system",
          content: `Approval resume failed: ${err instanceof Error ? err.message : String(err)}`,
          timestamp: new Date().toLocaleTimeString(),
          status: "error",
        },
      ]);
    } finally {
      setIsStreaming(false);
      setLiveStatus("");
    }
  }

  function onSubmitForm(e: FormEvent) {
    e.preventDefault();
    void submitPrompt(input);
  }

  const ragToolCount = overview?.mcp_tools.filter((t) => t.server === "rag").length ?? 0;
  const opsToolCount = overview?.mcp_tools.filter((t) => t.server === "ops").length ?? 0;

  return (
    <div className="flex flex-col h-screen bg-obsidian text-slate-100">
      {/* Top Command Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-borderc bg-panel/90 px-5 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/15 border border-cyan-500/30">
            <ShieldCheck className="h-5 w-5 text-cyan-400" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-white">
              AegisOps <span className="text-cyan-400 font-normal">Engineering Copilot</span>
            </h1>
            <p className="text-[11px] text-slate-400 font-mono">thread: {threadId}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-300">
            <Cpu className="h-3.5 w-3.5 text-cyan-400" />
            {overview?.models.chat_model ?? "ollama"}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-300">
            <Database className="h-3.5 w-3.5 text-emerald-400" />
            pgvector {overview?.checks.postgres?.status === "ok" ? "ok" : "..."}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-300">
            <Wrench className="h-3.5 w-3.5 text-amber-400" />
            MCP: rag({ragToolCount}) ops({opsToolCount})
          </span>
          <button
            type="button"
            onClick={handleNewSession}
            disabled={isStreaming}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs font-sans font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50 transition"
          >
            <Plus className="h-3.5 w-3.5" />
            New Session
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 min-h-0">
        {/* Left Chat & HITL Column */}
        <main className="lg:col-span-7 xl:col-span-8 flex flex-col min-h-0">
          <div className="flex-1 overflow-y-auto px-5 py-5 space-y-4">
            {messages.length === 0 && (
              <div className="max-w-2xl mx-auto pt-8 space-y-6">
                <div className="space-y-2">
                  <div className="inline-flex items-center gap-1.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 px-3 py-1 text-xs text-cyan-300">
                    <Sparkles className="h-3.5 w-3.5" />
                    Multi-Agent LangGraph + MCP v2 + Docker Sandbox
                  </div>
                  <h2 className="text-2xl font-bold text-white">
                    Diagnose incidents, verify fixes in isolation, and approve patches safely.
                  </h2>
                  <p className="text-sm text-slate-400">
                    Select a scenario below or enter your own engineering query. Destructive actions
                    automatically pause for your approval.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  {DEMO_PROMPTS.map((demo) => (
                    <button
                      key={demo.label}
                      type="button"
                      disabled={isStreaming}
                      onClick={() => void submitPrompt(demo.prompt)}
                      className="text-left rounded-xl border border-slate-800 bg-panel hover:border-cyan-500/50 hover:bg-slate-900 p-3.5 transition space-y-1.5"
                    >
                      <div className="text-xs font-semibold text-cyan-300">{demo.label}</div>
                      <p className="text-[11px] text-slate-400 line-clamp-3">{demo.prompt}</p>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                {msg.role !== "user" && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-cyan-500/15 border border-cyan-500/30 mt-0.5">
                    <Bot className="h-4 w-4 text-cyan-300" />
                  </div>
                )}

                <div
                  className={`max-w-3xl rounded-xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                    msg.role === "user"
                      ? "bg-cyan-600/90 text-white"
                      : msg.role === "system"
                        ? "border border-amber-500/40 bg-amber-950/25 text-amber-200 text-xs"
                        : "border border-slate-800 bg-panel text-slate-100"
                  }`}
                >
                  <div>{msg.content}</div>
                  <div className="mt-1.5 text-[10px] opacity-60">{msg.timestamp}</div>
                </div>

                {msg.role === "user" && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-800 border border-slate-700 mt-0.5">
                    <User className="h-4 w-4 text-slate-300" />
                  </div>
                )}
              </div>
            ))}

            {pendingApproval && (
              <ApprovalCard
                approval={pendingApproval}
                disabled={isStreaming}
                onDecide={(approved, comment) => void handleApprovalDecision(approved, comment)}
              />
            )}

            {isStreaming && (
              <div className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-950/30 px-3 py-2 text-xs text-cyan-200 font-mono">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-400" />
                {liveStatus || "Agents working..."}
              </div>
            )}

            <div ref={bottomRef} />
          </div>

          {/* Prompt Composer */}
          <form
            onSubmit={onSubmitForm}
            className="border-t border-borderc bg-panel/80 px-5 py-3.5"
          >
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={isStreaming || Boolean(pendingApproval)}
                placeholder={
                  pendingApproval
                    ? "Approve or reject the pending action above to continue..."
                    : "Ask AegisOps to investigate logs, search runbooks, or verify a code fix..."
                }
                className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none disabled:opacity-50"
              />
              <button
                type="submit"
                disabled={isStreaming || !input.trim() || Boolean(pendingApproval)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-50 transition"
              >
                <Send className="h-4 w-4" />
                Send
              </button>
            </div>
          </form>
        </main>

        {/* Right Live Trace / Citations / Sandbox Drawer */}
        <div className="lg:col-span-5 xl:col-span-4 min-h-0 h-[42vh] lg:h-auto">
          <InspectorPanel plan={plan} trace={trace} docs={docs} artifacts={artifacts} />
        </div>
      </div>
    </div>
  );
}
