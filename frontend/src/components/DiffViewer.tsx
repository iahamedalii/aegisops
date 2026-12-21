interface DiffViewerProps {
  diffText: string;
  title?: string;
}

export function DiffViewer({ diffText, title }: DiffViewerProps) {
  const lines = diffText.replace(/\r\n/g, "\n").split("\n");
  while (lines.length > 0 && lines[lines.length - 1] === "") {
    lines.pop();
  }

  return (
    <div className="rounded border border-borderStrong bg-paper overflow-hidden">
      {title && (
        <div className="border-b border-borderSoft bg-latte px-3 py-1.5 text-[13px] font-mono text-cocoa">
          {title}
        </div>
      )}
      <div className="overflow-x-auto bg-linen py-2 font-mono text-xs leading-6">
        {lines.map((line, idx) => {
          let rowCls = "px-3 text-espresso";
          if (line.startsWith("+") && !line.startsWith("+++")) {
            rowCls = "px-3 bg-sageBg text-sageText border-l-2 border-sageBorder";
          } else if (line.startsWith("-") && !line.startsWith("---")) {
            rowCls = "px-3 bg-rustBg text-rustText border-l-2 border-rustBorder";
          } else if (line.startsWith("@@")) {
            rowCls = "px-3 bg-parchment/70 text-cocoa font-medium";
          } else if (line.startsWith("---") || line.startsWith("+++")) {
            rowCls = "px-3 text-taupe text-[13px]";
          }
          return (
            <div key={idx} className={`${rowCls} whitespace-pre`}>
              {line || " "}
            </div>
          );
        })}
      </div>
    </div>
  );
}
