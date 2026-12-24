import type { AgentTraceEntry } from "../types/aegis";

export interface HumanTraceStep {
  actor: string;
  headline: string;
  plainDetail: string;
  stageKey: "plan" | "runbooks" | "ops" | "sandbox" | "review";
}

export function describeTraceEntry(ev: AgentTraceEntry): HumanTraceStep {
  const { agent, action, detail } = ev;

  if (agent === "planner") {
    if (action === "route:rag_agent") {
      return {
        actor: "Coordinator",
        headline: "Searching internal runbooks & postmortems",
        plainDetail: detail.replace(/^routed\s*->\s*rag_agent:\s*/i, ""),
        stageKey: "plan",
      };
    }
    if (action === "route:ops_agent") {
      return {
        actor: "Coordinator",
        headline: "Delegating to workspace & log inspector",
        plainDetail: detail.replace(/^routed\s*->\s*ops_agent:\s*/i, ""),
        stageKey: "plan",
      };
    }
    if (action === "route:coding_agent") {
      return {
        actor: "Coordinator",
        headline: "Delegating fix & verification to sandbox",
        plainDetail: detail.replace(/^routed\s*->\s*coding_agent:\s*/i, ""),
        stageKey: "plan",
      };
    }
    if (action === "route:synthesize" || action === "max_steps_guard") {
      return {
        actor: "Coordinator",
        headline: "Wrapping up into final summary",
        plainDetail: detail.replace(/^routed\s*->\s*synthesize:\s*/i, ""),
        stageKey: "review",
      };
    }
    return {
      actor: "Coordinator",
      headline: "Planning next step",
      plainDetail: detail,
      stageKey: "plan",
    };
  }

  if (agent === "rag_agent") {
    const rewritten = action.includes("rewrite");
    return {
      actor: "Runbook Search",
      headline: rewritten
        ? "Refined query & fetched matching runbook sections"
        : "Retrieved relevant runbook & postmortem sections",
      plainDetail: detail,
      stageKey: "runbooks",
    };
  }

  if (agent === "ops_agent") {
    if (action === "inspect_repo_file") {
      return {
        actor: "Workspace Inspector",
        headline: "Read source or configuration file",
        plainDetail: detail,
        stageKey: "ops",
      };
    }
    if (action === "search_code") {
      return {
        actor: "Workspace Inspector",
        headline: "Searched repository code",
        plainDetail: detail,
        stageKey: "ops",
      };
    }
    if (action === "read_logs") {
      return {
        actor: "Workspace Inspector",
        headline: "Checked service error logs",
        plainDetail: detail,
        stageKey: "ops",
      };
    }
    if (action === "list_incidents") {
      return {
        actor: "Workspace Inspector",
        headline: "Checked recorded incidents",
        plainDetail: detail,
        stageKey: "ops",
      };
    }
    if (action === "list_workspace_files") {
      return {
        actor: "Workspace Inspector",
        headline: "Listed files in workspace",
        plainDetail: detail,
        stageKey: "ops",
      };
    }
    if (action.endsWith(":awaiting_hitl")) {
      const toolName = action.split(":")[0];
      return {
        actor: "Approval Gate",
        headline: `Prepared "${toolName}" for your review`,
        plainDetail: "Paused automatically because this action writes changes to disk.",
        stageKey: "review",
      };
    }
    if (action === "plan_tool") {
      return {
        actor: "Workspace Inspector",
        headline: "Retrying tool call formatting",
        plainDetail: "Encountered a malformed tool request; coordinator will retry cleanly.",
        stageKey: "ops",
      };
    }
    return {
      actor: "Workspace Inspector",
      headline: action,
      plainDetail: detail,
      stageKey: "ops",
    };
  }

  if (agent === "coding_agent") {
    return {
      actor: "Docker Sandbox",
      headline:
        ev.status === "ok"
          ? "Code fix verified with pytest in isolated container"
          : "Sandbox verification reported a failure",
      plainDetail: detail,
      stageKey: "sandbox",
    };
  }

  if (agent === "hitl_gate") {
    const toolName = action.split(":")[0];
    if (action.endsWith(":approved")) {
      return {
        actor: "Approval Gate",
        headline: `Approved & executed "${toolName}"`,
        plainDetail: detail,
        stageKey: "review",
      };
    }
    if (action.endsWith(":rejected")) {
      return {
        actor: "Approval Gate",
        headline: `Rejected "${toolName}" — no files modified`,
        plainDetail: detail,
        stageKey: "review",
      };
    }
    return {
      actor: "Approval Gate",
      headline: `Approval gate update (${action})`,
      plainDetail: detail,
      stageKey: "review",
    };
  }

  if (agent === "synthesize") {
    return {
      actor: "Final Report",
      headline: "Compiled grounded summary",
      plainDetail: detail,
      stageKey: "review",
    };
  }

  if (agent === "system") {
    const headline =
      action === "network_error"
        ? "Stream connection interrupted"
        : action === "approval_error"
          ? "Approval resume failed"
          : "Orchestrator error";
    return {
      actor: "System Error",
      headline,
      plainDetail: detail,
      stageKey: "review",
    };
  }

  return {
    actor: agent,
    headline: action,
    plainDetail: detail,
    stageKey: "plan",
  };
}

export function humanizeWorkerName(worker?: string): string {
  switch (worker) {
    case "rag_agent":
      return "Runbook Search";
    case "ops_agent":
      return "Workspace Inspector";
    case "coding_agent":
      return "Docker Sandbox";
    case "synthesize":
      return "Final Report";
    default:
      return worker ?? "Assistant";
  }
}
