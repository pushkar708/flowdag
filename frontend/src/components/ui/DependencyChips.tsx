interface DependencyChipsProps {
  deps: string[];
}

export function DependencyChips({ deps }: DependencyChipsProps) {
  if (deps.length === 0) {
    return <span className="text-xs text-slate-500">None</span>;
  }

  return (
    <div className="flex flex-wrap gap-1">
      {deps.map((dep) => (
        <span
          key={dep}
          className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] text-slate-300"
        >
          {dep}
        </span>
      ))}
    </div>
  );
}
