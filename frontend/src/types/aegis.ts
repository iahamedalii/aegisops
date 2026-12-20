export interface DependencyStatus {
  status: "ok" | "error";
  latency_ms: number;
  detail: string;
}

export interface MCPToolInfo {
  name: string;
  server: string;
  description: string;
  destructive: boolean;
}

export interface SystemOverview {
  service: string;
  version: string;
  environment: string;
  models: {
    provider: string;
    chat_model: string;
    coding_model: string;
    embed_model: string;
  };
  checks: Record<string, DependencyStatus>;
  mcp_tools: MCPToolInfo[];
}

export interface PlanStep {
  step_id?: string;
  worker?: string;
  goal?: string;
  status?: string;
}

export interface RetrievedDoc {
  chunk_id: string;
  filename: string;
  doc_type: string;
  section_header: string;
  rrf_score?: number;
  dense_score?: number | null;
  bm25_score?: number | null;
  snippet?: string;
  content?: string;
}

export interface CodeArtifact {
  target_path: string;
  module_filename: string;
  test_filename: string;
  original_snippet?: string;
  replacement_snippet?: string;
  unified_diff?: string;
  explanation?: string;
  attempts: number;
  sandbox_status: "passed" | "failed" | "timeout" | "error";
  sandbox_exit_code?: number | null;
  sandbox_stdout?: string;
  sandbox_stderr?: string;
  sandbox_duration_ms?: number;
}

export interface PendingApproval {
  tool_name: string;
  server?: string;
  arguments: Record<string, unknown>;
  reason: string;
  destructive: boolean;
  target_path?: string | null;
  unified_diff_preview?: string | null;
}

export interface AgentTraceEntry {
  step: number;
  agent: string;
  action: string;
  status: "ok" | "interrupted" | "skipped" | "error";
  duration_ms: number;
  detail: string;
}

export interface OrchestratorTurn {
  thread_id: string;
  status: "completed" | "interrupted";
  final_response: string;
  step_count: number;
  plan: PlanStep[];
  retrieved_docs: RetrievedDoc[];
  code_artifacts: CodeArtifact[];
  pending_approval: PendingApproval | null;
  agent_trace: AgentTraceEntry[];
  error_log: Record<string, unknown>[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp: string;
  status?: "streaming" | "completed" | "interrupted" | "error";
}

export interface StreamEventPayload {
  event: string;
  thread_id?: string;
  node?: string;
  step_count?: number;
  next_worker?: string;
  latest_trace?: AgentTraceEntry | null;
  plan?: PlanStep[] | null;
  retrieved_docs?: RetrievedDoc[] | null;
  code_artifacts?: CodeArtifact[] | null;
  pending_approval?: PendingApproval | null;
  data?: OrchestratorTurn;
  detail?: string;
}
