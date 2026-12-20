interface DiffViewerProps {
  diffText: string;
  title?: string;
}

export function DiffViewer({ diffText, title }: DiffViewerProps) {
  const lines = diffText.split("\n");
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950 overflow-hidden">
      {title && (
        <div className="border-b border-slate-800 bg-slate-900/80 px-3 py-1.5 text-xs font-mono text-slate-300">
          {title}
        </div>
      )}
      <pre className="p-3 text-xs leading-relaxed overflow-x-auto">
        {lines.map((line, idx) => {
          let cls = "text-slate-300";
          if (line.startsWith("+") && !line.startsWith("+++")) {
            cls = "bg-emerald-950/60 text-emerald-300 block -mx-3 px-3";
          } else if (line.startsWith("-") && !line.startsWith("---")) {
            cls = "bg-rose-950/60 text-rose-300 block -mx-3 px-3";
          } else if (line.startsWith("@@")) {
            cls = "text-cyan-400 block";
          }
          return (
            <span key={idx} className={cls}>
              {line || " "}
              {"\n"}
            </span>
          );
        })}
      </pre>
    </div>
  );
}
