import { AlertCircle } from 'lucide-react';

interface AlertBannerProps {
  title?: string;
  message: string;
  className?: string;
}

export function AlertBanner({ title, message, className = '' }: AlertBannerProps) {
  return (
    <div
      className={`flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200 ${className}`}
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
      <div>
        {title && <div className="font-semibold text-rose-100">{title}</div>}
        <div className={title ? 'mt-0.5 text-rose-200/90' : ''}>{message}</div>
      </div>
    </div>
  );
}
