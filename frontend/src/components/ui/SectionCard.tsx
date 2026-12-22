import type { ReactNode } from 'react';

interface SectionCardProps {
  title?: string;
  rightSlot?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function SectionCard({ title, rightSlot, children, className = '' }: SectionCardProps) {
  return (
    <div className={`rounded-xl border border-slate-800 bg-slate-900/70 p-5 ${className}`}>
      {(title || rightSlot) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-semibold text-white">{title}</h2>}
          {rightSlot}
        </div>
      )}
      {children}
    </div>
  );
}
