import { ArrowRight, Loader2 } from "lucide-react";
import type { AgentTraceEntry, PendingApproval } from "../types/aegis";
import { describeTraceEntry } from "../utils/traceLabels";

interface WorkflowStripProps {
  trace: AgentTraceEntry[];
  isStreaming: boolean;
  liveStatus: string;
  pendingApproval: PendingApproval | null;
  hasCompleted: boolean;
}

type StageId = "plan" | "runbooks" | "ops" | "sandbox" | "review";
type StageState = "idle" | "active" | "done" | "waiting" | "error";

const STAGES: { id: StageId; num: string; label: string }[] = [
  { id: "plan", num: "01", label: "Plan" },
  { id: "runbooks", num: "02", label: "Runbooks" },
  { id: "ops", num: "03", label: "Inspect" },
  { id: "sandbox", num: "04", label: "Sandbox" },
  { id: "review", num: "05", label: "Approve & Report" },
];

function computeStageStates(
  trace: AgentTraceEntry[],
  isStreaming: boolean,
  pendingApproval: PendingApproval | null,
  hasCompleted: boolean,
): Record<StageId, StageState> {
  const states: Record<StageId, StageState> = {
    plan: "idle",
    runbooks: "idle",
    ops: "idle",
    sandbox: "idle",
    review: "idle",
  };

  let lastStage: StageId | null = null;
  for (const ev of trace) {
    const info = describeTraceEntry(ev);
    if (ev.status === "error") {
      const targetStage: StageId = ev.agent === "system" && lastStage ? lastStage : info.stageKey;
      states[targetStage] = "error";
      lastStage = targetStage;
    } else if (ev.status === "interrupted") {
      states.review = "waiting";
      lastStage = "review";
    } else {
      lastStage = info.stageKey;
      if (states[info.stageKey] !== "error" || ev.status === "ok") {
        states[info.stageKey] = "done";
      }
    }
  }

  if (pendingApproval) {
    states.review = "waiting";
  } else if (isStreaming) {
    const lastEv = trace[trace.length - 1];
    if (!lastEv) {
      states.plan = "active";
    } else if (lastEv.agent === "planner" && lastEv.action === "route:rag_agent") {
      states.runbooks = "active";
    } else if (lastEv.agent === "planner" && lastEv.action === "route:ops_agent") {
      states.ops = "active";
    } else if (lastEv.agent === "planner" && lastEv.action === "route:coding_agent") {
      states.sandbox = "active";
    } else if (lastEv.agent === "planner" && lastEv.action === "route:synthesize") {
      states.review = "active";
    } else if (lastStage) {
      states.plan = "active";
    }
  } else if (hasCompleted && trace.length > 0) {
    states.review = "done";
  }

  return states;
}

export function WorkflowStrip({
  trace,
  isStreaming,
  liveStatus,
  pendingApproval,
  hasCompleted,
}: WorkflowStripProps) {
  const stageStates = computeStageStates(trace, isStreaming, pendingApproval, hasCompleted);

  return (
    <div className="border-b border-borderSoft bg-latte px-5 py-2 flex items-center justify-between gap-4 overflow-x-auto">
      <nav aria-label="Workflow progression" className="flex items-center gap-1.5 shrink-0">
        {STAGES.map((stage, idx) => {
          const st = stageStates[stage.id];

          let itemCls = "text-taupe border-transparent";
          let numCls = "text-taupe/80";

          if (st === "done") {
            itemCls = "text-espresso border-mocha font-medium";
            numCls = "text-mocha";
          } else if (st === "active") {
            itemCls = "bg-mocha text-paper border-mochaDark font-medium rounded px-2.5 py-0.5";
            numCls = "text-parchment";
          } else if (st === "waiting") {
            itemCls =
              "bg-ochreBg text-ochreText border-ochreBorder border font-medium rounded px-2.5 py-0.5";
            numCls = "text-ochreText";
          } else if (st === "error") {
            itemCls =
              "bg-rustBg text-rustText border-rustBorder border font-medium rounded px-2.5 py-0.5";
            numCls = "text-rustText";
          }

          const isPill = st === "active" || st === "waiting" || st === "error";
          const underlineCls =
            !isPill && st === "done"
              ? "border-b-2 border-mocha pb-0.5 px-1"
              : !isPill
                ? "px-1 pb-0.5"
                : "";

          const arrowCls =
            st === "done" || st === "active" ? "text-mocha" : "text-borderStrong";

          return (
            <div key={stage.id} className="flex items-center gap-1.5">
              <div className={`inline-flex items-center gap-1.5 text-xs ${itemCls} ${underlineCls}`}>
                {st === "active" && <Loader2 className="h-3 w-3 animate-spin shrink-0" />}
                <span className={`font-mono text-[12px] ${numCls}`}>{stage.num}</span>
                <span>{stage.label}</span>
              </div>
              {idx < STAGES.length - 1 && (
                <ArrowRight className={`h-3.5 w-3.5 shrink-0 ${arrowCls}`} />
              )}
            </div>
          );
        })}
      </nav>

      {/* Single-line right-aligned contextual note only when active or waiting */}
      <div className="hidden md:flex items-center gap-2 text-xs min-w-0">
        {pendingApproval ? (
          <span className="truncate font-medium text-ochreText">
            Awaiting approval for {pendingApproval.tool_name}
          </span>
        ) : isStreaming ? (
          <span className="truncate text-cocoa">{liveStatus || "Working..."}</span>
        ) : trace.some((ev) => ev.status === "error") ? (
          <span className="truncate font-medium text-rustText">
            Run failed — inspect Activity errors
          </span>
        ) : hasCompleted && trace.length > 0 ? (
          <span className="truncate font-mono text-[13px] text-taupe">
            {trace.length} steps completed
          </span>
        ) : null}
      </div>
    </div>
  );
}
