import { useEffect, useState } from 'react';
import { ArrowLeft, Ban, Clock, Pencil, Play, Trash2 } from 'lucide-react';
import type { ExecutionDetail, PipelineDetail, TaskStatus } from '../types';
import { formatDuration, formatRelativeDate, formatTime } from '../utils/format';
import { readStorage, removeStorage, writeStorage } from '../utils/storage';
import { DagGraph, type DagNodeData } from './DagGraph';
import { StatusBadge } from './StatusBadge';
import { AlertBanner } from './ui/AlertBanner';
import { Button } from './ui/Button';
import { DependencyChips } from './ui/DependencyChips';
import { SectionCard } from './ui/SectionCard';
import { StatCard } from './ui/StatCard';

interface TaskRowData {
  id: string;
  key: string;
  name: string;
  status: TaskStatus | 'IDLE';
  depends_on: string[];
  attemptsLabel: string;
  started_at: string | null;
  finished_at: string | null;
  durationLabel: string;
  detail: string | null;
  tone: 'error' | 'warning' | 'success' | 'muted';
}

interface ExecutionViewProps {
  pipeline: PipelineDetail;
  execution: ExecutionDetail | null;
  triggering: boolean;
  cancelling: boolean;
  onBack: () => void;
  onEdit: () => void;
  onRun: () => void;
  onCancelExecution: () => void;
  onDelete: () => void;
  onSelectExecution: (executionId: string) => void;
}

export function ExecutionView({
  pipeline,
  execution,
  triggering,
  cancelling,
  onBack,
  onEdit,
  onRun,
  onCancelExecution,
  onDelete,
  onSelectExecution,
}: ExecutionViewProps) {
  const selectionKey = execution ? `flowdag:selected-task:${execution.id}` : null;
  const [selectedTaskKey, setSelectedTaskKey] = useState<string | null>(() =>
    selectionKey ? readStorage<string>(selectionKey) : null,
  );

  useEffect(() => {
    setSelectedTaskKey(selectionKey ? readStorage<string>(selectionKey) : null);
  }, [selectionKey]);

  const selectTask = (key: string | null) => {
    setSelectedTaskKey(key);
    if (!selectionKey) return;
    if (key) {
      writeStorage(selectionKey, key);
    } else {
      removeStorage(selectionKey);
    }
  };

  const dagNodes: DagNodeData[] = execution
    ? execution.tasks.map((t) => ({
        key: t.task_key,
        name: t.task_name,
        depends_on: t.depends_on,
        layer: t.layer,
        status: t.status,
        duration_ms: t.duration_ms,
        configured_duration_ms: t.configured_duration_ms,
        should_fail: t.should_fail,
      }))
    : pipeline.tasks.map((t) => ({
        key: t.key,
        name: t.name,
        depends_on: t.depends_on,
        layer: t.layer,
        configured_duration_ms: t.duration_ms,
        should_fail: t.should_fail,
      }));

  const tableRows: TaskRowData[] = execution
    ? execution.tasks.map((t) => ({
        id: t.id,
        key: t.task_key,
        name: t.task_name,
        status: t.status,
        depends_on: t.depends_on,
        attemptsLabel: `${t.attempt}/${1 + (t.max_retries ?? 0)}`,
        started_at: t.started_at,
        finished_at: t.finished_at,
        durationLabel: formatDuration(t.duration_ms),
        detail: t.error_message || null,
        tone:
          t.status === 'FAILED'
            ? 'error'
            : t.status === 'SUCCEEDED'
              ? 'success'
              : t.status === 'SKIPPED' || t.status === 'RUNNING'
                ? 'warning'
                : 'muted',
      }))
    : pipeline.tasks.map((t) => ({
        id: t.id,
        key: t.key,
        name: t.name,
        status: 'IDLE',
        depends_on: t.depends_on,
        attemptsLabel: `max ${1 + (t.max_retries ?? 0)}`,
        started_at: null,
        finished_at: null,
        durationLabel: `~${formatDuration(t.duration_ms)}`,
        detail: t.should_fail
          ? `Always fails${t.error_message ? `: ${t.error_message}` : ''}`
          : t.fail_first_n > 0
            ? `Fails first ${t.fail_first_n} attempt(s) then succeeds`
            : null,
        tone: t.should_fail ? 'error' : t.fail_first_n > 0 ? 'warning' : 'muted',
      }));

  const isExecutionActive =
    execution?.status === 'QUEUED' || execution?.status === 'RUNNING';

  const selectedTask = execution?.tasks.find((t) => t.task_key === selectedTaskKey);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <button
            onClick={onBack}
            className="mb-1 inline-flex items-center gap-1.5 text-sm text-slate-400 transition hover:text-slate-100"
          >
            <ArrowLeft className="h-4 w-4" />
            All pipelines
          </button>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-bold text-white">{pipeline.name}</h1>
            {execution && <StatusBadge status={execution.status} />}
          </div>
          {pipeline.description && (
            <p className="text-sm text-slate-400">{pipeline.description}</p>
          )}
        </div>

        <div className="flex items-center gap-2.5">
          {isExecutionActive && (
            <Button
              variant="secondary"
              onClick={onCancelExecution}
              disabled={cancelling}
              className="border-amber-500/40 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20"
            >
              <Ban className="h-4 w-4" />
              {cancelling ? 'Cancelling...' : 'Cancel Run'}
            </Button>
          )}
          <Button variant="secondary" onClick={onEdit}>
            <Pencil className="h-4 w-4" />
            Edit
          </Button>
          <Button variant="primary" onClick={onRun} disabled={triggering}>
            <Play className="h-4 w-4 fill-current" />
            {triggering ? 'Queueing...' : 'Run Pipeline'}
          </Button>
          <Button
            variant="secondary"
            onClick={onDelete}
            title="Delete pipeline"
            className="px-2.5 hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-400"
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {pipeline.executions.length > 0 && (
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          <span className="shrink-0 text-xs font-medium uppercase tracking-wide text-slate-500">
            Runs:
          </span>
          {pipeline.executions.map((ex) => {
            const active = execution?.id === ex.id;
            return (
              <button
                key={ex.id}
                onClick={() => {
                  selectTask(null);
                  onSelectExecution(ex.id);
                }}
                className={`inline-flex shrink-0 items-center gap-2 rounded-lg border px-3 py-1.5 text-xs transition ${
                  active
                    ? 'border-sky-500/60 bg-sky-500/10 text-white'
                    : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:border-slate-700 hover:text-slate-200'
                }`}
              >
                <StatusBadge status={ex.status} />
                <span className="font-mono">{formatTime(ex.created_at)}</span>
                {ex.duration_ms !== null && (
                  <span className="text-slate-500">({formatDuration(ex.duration_ms)})</span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {execution ? (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <StatCard label="Status">
            <StatusBadge status={execution.status} />
          </StatCard>
          <StatCard label="Started At">
            <div className="font-mono text-sm text-white">{formatTime(execution.started_at)}</div>
            <div className="text-xs text-slate-500">{formatRelativeDate(execution.created_at)}</div>
          </StatCard>
          <StatCard label="Finished At">
            <div className="font-mono text-sm text-white">{formatTime(execution.finished_at)}</div>
          </StatCard>
          <StatCard label="Total Duration">
            <div className="font-mono text-sm text-white">
              {formatDuration(execution.duration_ms)}
            </div>
          </StatCard>
        </div>
      ) : (
        <div className="flex items-center gap-3 rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-5 text-sm text-slate-300">
          <Clock className="h-5 w-5 shrink-0 text-slate-500" />
          <span>
            This pipeline has not been executed yet. Preview the graph below and click{' '}
            <strong className="text-white">Run Pipeline</strong> to start.
          </span>
        </div>
      )}

      {execution?.error_summary && (
        <AlertBanner
          title={execution.status === 'CANCELLED' ? 'Execution Cancelled' : 'Execution Failed'}
          message={execution.error_summary}
        />
      )}

      <SectionCard
        title={execution ? 'Live Execution Graph' : 'Pipeline Graph Preview'}
        rightSlot={
          <span className="text-xs text-slate-400">
            {execution
              ? 'Click a node to inspect task details'
              : `${pipeline.tasks.length} tasks configured`}
          </span>
        }
      >
        <DagGraph
          nodes={dagNodes}
          selectedKey={selectedTaskKey}
          onSelectNode={(key) => selectTask(selectedTaskKey === key ? null : key)}
        />
      </SectionCard>

      {selectedTask && (
        <div className="rounded-xl border border-sky-500/30 bg-slate-900/90 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <span className="font-semibold text-white">{selectedTask.task_name}</span>
              <span className="font-mono text-xs text-slate-400">{selectedTask.task_key}</span>
              <StatusBadge status={selectedTask.status} />
            </div>
            <span className="font-mono text-xs text-slate-400">
              Duration: {formatDuration(selectedTask.duration_ms)}
            </span>
          </div>
          {selectedTask.error_message && (
            <div className="mt-2 rounded-lg border border-rose-500/30 bg-rose-950/40 px-3 py-2 font-mono text-xs text-rose-200">
              {selectedTask.error_message}
            </div>
          )}
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 px-5 py-3.5">
          <h2 className="text-base font-semibold text-white">Task Breakdown</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-950/60 text-xs font-semibold uppercase tracking-wide text-slate-400">
              <tr>
                <th className="px-5 py-3">Task</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Attempts</th>
                <th className="px-4 py-3">Depends On</th>
                <th className="px-4 py-3">Started</th>
                <th className="px-4 py-3">Finished</th>
                <th className="px-4 py-3">Duration</th>
                <th className="px-5 py-3">Details / Error</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {tableRows.map((row) => {
                const isSelected = execution && selectedTaskKey === row.key;
                return (
                  <tr
                    key={row.id}
                    onClick={execution ? () => selectTask(row.key) : undefined}
                    className={`transition hover:bg-slate-800/40 ${
                      execution ? 'cursor-pointer' : ''
                    } ${isSelected ? 'bg-sky-500/10' : ''}`}
                  >
                    <td className="px-5 py-3.5">
                      <div className="font-medium text-white">{row.name}</div>
                      <div className="font-mono text-xs text-slate-500">{row.key}</div>
                    </td>
                    <td className="px-4 py-3.5">
                      <StatusBadge status={row.status} />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 font-mono text-xs text-slate-300">
                      {row.attemptsLabel}
                    </td>
                    <td className="px-4 py-3.5">
                      <DependencyChips deps={row.depends_on} />
                    </td>
                    <td className="px-4 py-3.5 font-mono text-xs text-slate-300">
                      {formatTime(row.started_at)}
                    </td>
                    <td className="px-4 py-3.5 font-mono text-xs text-slate-300">
                      {formatTime(row.finished_at)}
                    </td>
                    <td className="px-4 py-3.5 font-mono text-xs text-slate-200">
                      {row.durationLabel}
                    </td>
                    <td className="max-w-sm px-5 py-3.5 text-xs">
                      {row.detail ? (
                        <span
                          className={
                            row.tone === 'error'
                              ? 'text-rose-300'
                              : row.tone === 'success'
                                ? 'text-emerald-300'
                                : row.tone === 'warning'
                                  ? 'text-amber-300'
                                  : 'text-slate-300'
                          }
                        >
                          {row.detail}
                        </span>
                      ) : (
                        <span className="text-slate-600">-</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
