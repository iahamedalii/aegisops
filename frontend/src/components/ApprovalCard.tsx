import { useState } from "react";
import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import type { PendingApproval } from "../types/aegis";
import { DiffViewer } from "./DiffViewer";

interface ApprovalCardProps {
  approval: PendingApproval;
  disabled: boolean;
  onDecide: (approved: boolean, comment: string) => void;
}

export function ApprovalCard({ approval, disabled, onDecide }: ApprovalCardProps) {
  const [comment, setComment] = useState("");

  return (
    <div className="rounded-xl border border-amber-500/50 bg-amber-950/20 p-4 shadow-lg space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <AlertTriangle className="h-5 w-5 text-amber-400 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-amber-200">
              Human-in-the-Loop Approval Required
            </h3>
            <p className="text-xs text-amber-300/80">
              Guarded destructive MCP tool{" "}
              <code className="rounded bg-amber-900/50 px-1.5 py-0.5 text-amber-100">
                {approval.tool_name}
              </code>{" "}
              is paused awaiting your review.
            </p>
          </div>
        </div>
        <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 text-[11px] font-medium text-amber-300 border border-amber-500/30">
          destructiveHint=true
        </span>
      </div>

      <div className="text-xs text-slate-300 space-y-1">
        <div>
          <span className="text-slate-400">Reason:</span> {approval.reason}
        </div>
        {approval.target_path && (
          <div>
            <span className="text-slate-400">Target Path:</span>{" "}
            <code className="text-cyan-300">{approval.target_path}</code>
          </div>
        )}
      </div>

      {approval.unified_diff_preview ? (
        <DiffViewer
          diffText={approval.unified_diff_preview}
          title={approval.target_path ?? "Proposed Patch Diff"}
        />
      ) : (
        <pre className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300 overflow-x-auto">
          {JSON.stringify(approval.arguments, null, 2)}
        </pre>
      )}

      <div className="flex flex-col sm:flex-row gap-2 pt-1">
        <input
          type="text"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          disabled={disabled}
          placeholder="Optional reviewer note (e.g., LGTM or hold off)..."
          className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
        />
        <div className="flex gap-2">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onDecide(true, comment)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50 transition"
          >
            <CheckCircle2 className="h-4 w-4" />
            Approve &amp; Execute
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onDecide(false, comment)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600/90 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50 transition"
          >
            <XCircle className="h-4 w-4" />
            Reject
          </button>
        </div>
      </div>
    </div>
  );
}
