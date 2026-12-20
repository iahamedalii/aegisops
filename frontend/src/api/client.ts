import type { StreamEventPayload, SystemOverview } from "../types/aegis";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export async function fetchSystemOverview(): Promise<SystemOverview> {
  const res = await fetch(`${API_BASE}/api/v1/system/overview`);
  if (!res.ok) {
    throw new Error(`Overview request failed (${res.status})`);
  }
  return (await res.json()) as SystemOverview;
}

async function readSSEStream(
  response: Response,
  onEvent: (event: StreamEventPayload) => void,
): Promise<void> {
  if (!response.ok || !response.body) {
    const errText = await response.text().catch(() => "");
    throw new Error(`Stream request failed (${response.status}): ${errText}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      const trimmed = block.trim();
      if (!trimmed) continue;

      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of trimmed.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length === 0) continue;
      try {
        const parsed = JSON.parse(dataLines.join("\n")) as StreamEventPayload;
        onEvent({ ...parsed, event: parsed.event || eventName });
      } catch {
        // Ignore malformed partial chunk
      }
    }
  }
}

export async function streamOrchestratorRun(
  params: { thread_id?: string; message: string },
  onEvent: (event: StreamEventPayload) => void,
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/orchestrator/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  await readSSEStream(res, onEvent);
}

export async function streamApprovalDecision(
  params: { thread_id: string; approved: boolean; comment: string },
  onEvent: (event: StreamEventPayload) => void,
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/orchestrator/approve/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  await readSSEStream(res, onEvent);
}
