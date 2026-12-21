import { useState } from "react";
import { AlertTriangle, Check, X } from "lucide-react";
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
    <div className="rounded-md border-2 border-ochreBorder bg-paper overflow-hidden">
      {/* Header banner */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ochreBorder bg-ochreBg px-4 py-2.5">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-ochreText shrink-0" />
          <h3 className="font-serif text-sm font-semibold text-ochreText">
            Approval Required Before Writing Changes
          </h3>
        </div>
        <span className="rounded border border-ochreBorder bg-paper px-2 py-0.5 font-mono text-[13px] text-ochreText">
          {approval.tool_name}
        </span>
      </div>

      {/* Body */}
      <div className="p-4 space-y-3">
        <p className="text-xs leading-relaxed text-cocoa">
          Execution has paused because{" "}
          <code className="rounded border border-borderSoft bg-linen px-1.5 py-0.5 font-mono text-espresso">
            {approval.tool_name}
          </code>{" "}
          modifies workspace files. Nothing has been written yet. Review the proposed change below
          and choose whether to proceed.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 rounded border border-borderSoft bg-linen px-3 py-2 text-xs">
          <div>
            <span className="font-medium text-taupe block text-[13px] uppercase tracking-wide">
              Purpose
            </span>
            <span className="text-espresso">{approval.reason}</span>
          </div>
          {approval.target_path && (
            <div>
              <span className="font-medium text-taupe block text-[13px] uppercase tracking-wide">
                Target File
              </span>
              <code className="font-mono text-mochaDark">{approval.target_path}</code>
            </div>
          )}
        </div>

        {approval.unified_diff_preview ? (
          <DiffViewer
            diffText={approval.unified_diff_preview}
            title={approval.target_path ?? "Proposed Patch Diff"}
          />
        ) : (
          <pre className="rounded border border-borderSoft bg-linen p-3 font-mono text-xs text-espresso overflow-x-auto">
            {JSON.stringify(approval.arguments, null, 2)}
          </pre>
        )}

        <div className="flex flex-col sm:flex-row gap-2 pt-1">
          <input
            type="text"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            disabled={disabled}
            placeholder="Optional reviewer note (e.g., Looks good, apply patch)..."
            className="flex-1 rounded border border-borderStrong bg-paper px-3 py-2 text-xs text-espresso placeholder-taupe focus:border-mocha focus:outline-none disabled:opacity-50"
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={disabled}
              onClick={() => onDecide(true, comment)}
              className="inline-flex items-center gap-1.5 rounded border border-mochaDark bg-mocha px-3.5 py-2 text-xs font-medium text-paper hover:bg-mochaDark disabled:opacity-50 transition-colors"
            >
              <Check className="h-3.5 w-3.5" />
              Approve &amp; Apply
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onDecide(false, comment)}
              className="inline-flex items-center gap-1.5 rounded border border-rustBorder bg-rustBg px-3.5 py-2 text-xs font-medium text-rustText hover:bg-parchment disabled:opacity-50 transition-colors"
            >
              <X className="h-3.5 w-3.5" />
              Reject
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
