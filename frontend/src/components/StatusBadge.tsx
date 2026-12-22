import {
  Ban,
  CheckCircle2,
  Clock,
  Loader2,
  MinusCircle,
  SkipForward,
  XCircle,
} from 'lucide-react';
import type { ExecutionStatus, TaskStatus } from '../types';

type AnyStatus = ExecutionStatus | TaskStatus | 'IDLE';

const STYLES: Record<AnyStatus, { bg: string; text: string; border: string; label: string }> = {
  IDLE: {
    bg: 'bg-slate-800/80',
    text: 'text-slate-400',
    border: 'border-slate-700',
    label: 'Idle',
  },
  PENDING: {
    bg: 'bg-slate-800/80',
    text: 'text-slate-300',
    border: 'border-slate-700',
    label: 'Pending',
  },
  QUEUED: {
    bg: 'bg-indigo-500/15',
    text: 'text-indigo-300',
    border: 'border-indigo-500/30',
    label: 'Queued',
  },
  RUNNING: {
    bg: 'bg-sky-500/15',
    text: 'text-sky-300',
    border: 'border-sky-500/40',
    label: 'Running',
  },
  SUCCEEDED: {
    bg: 'bg-emerald-500/15',
    text: 'text-emerald-300',
    border: 'border-emerald-500/35',
    label: 'Succeeded',
  },
  FAILED: {
    bg: 'bg-rose-500/15',
    text: 'text-rose-300',
    border: 'border-rose-500/40',
    label: 'Failed',
  },
  SKIPPED: {
    bg: 'bg-amber-500/15',
    text: 'text-amber-300',
    border: 'border-amber-500/35',
    label: 'Skipped',
  },
  CANCELLED: {
    bg: 'bg-slate-700/40',
    text: 'text-slate-300',
    border: 'border-slate-500/40',
    label: 'Cancelled',
  },
};

export function StatusBadge({ status }: { status: AnyStatus }) {
  const s = STYLES[status] ?? STYLES.IDLE;

  const renderIcon = () => {
    switch (status) {
      case 'RUNNING':
        return <Loader2 className="h-3.5 w-3.5 animate-spin" />;
      case 'SUCCEEDED':
        return <CheckCircle2 className="h-3.5 w-3.5" />;
      case 'FAILED':
        return <XCircle className="h-3.5 w-3.5" />;
      case 'SKIPPED':
        return <SkipForward className="h-3.5 w-3.5" />;
      case 'CANCELLED':
        return <Ban className="h-3.5 w-3.5" />;
      case 'QUEUED':
      case 'PENDING':
        return <Clock className="h-3.5 w-3.5" />;
      default:
        return <MinusCircle className="h-3.5 w-3.5" />;
    }
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${s.bg} ${s.text} ${s.border}`}
    >
      {renderIcon()}
      {s.label}
    </span>
  );
}
