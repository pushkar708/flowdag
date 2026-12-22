import type { ReactNode } from 'react';

interface StatCardProps {
  label: string;
  labelClassName?: string;
  children: ReactNode;
}

export function StatCard({ label, labelClassName = 'text-slate-400', children }: StatCardProps) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className={`text-xs font-medium uppercase tracking-wide ${labelClassName}`}>
        {label}
      </div>
      <div className="mt-1.5">{children}</div>
    </div>
  );
}
