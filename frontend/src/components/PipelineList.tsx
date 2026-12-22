import { Eye, Pencil, Play, Plus, Trash2, Workflow } from 'lucide-react';
import type { PipelineSummary } from '../types';
import { formatDuration, formatRelativeDate } from '../utils/format';
import { StatusBadge } from './StatusBadge';
import { Button } from './ui/Button';
import { StatCard } from './ui/StatCard';

interface PipelineListProps {
  pipelines: PipelineSummary[];
  runningIds: Set<string>;
  onCreateNew: () => void;
  onSelect: (pipelineId: string) => void;
  onEdit: (pipelineId: string) => void;
  onRun: (pipelineId: string) => void;
  onDelete: (pipelineId: string) => void;
}

export function PipelineList({
  pipelines,
  runningIds,
  onCreateNew,
  onSelect,
  onEdit,
  onRun,
  onDelete,
}: PipelineListProps) {
  const activeCount = pipelines.filter(
    (p) =>
      p.latest_execution?.status === 'RUNNING' ||
      p.latest_execution?.status === 'QUEUED',
  ).length;
  const succeededCount = pipelines.filter(
    (p) => p.latest_execution?.status === 'SUCCEEDED',
  ).length;
  const failedCount = pipelines.filter(
    (p) => p.latest_execution?.status === 'FAILED',
  ).length;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatCard label="Total Pipelines">
          <div className="text-2xl font-semibold text-white">{pipelines.length}</div>
        </StatCard>
        <StatCard label="Active Runs" labelClassName="text-sky-400">
          <div className="text-2xl font-semibold text-sky-300">{activeCount}</div>
        </StatCard>
        <StatCard label="Last Succeeded" labelClassName="text-emerald-400">
          <div className="text-2xl font-semibold text-emerald-300">{succeededCount}</div>
        </StatCard>
        <StatCard label="Last Failed" labelClassName="text-rose-400">
          <div className="text-2xl font-semibold text-rose-300">{failedCount}</div>
        </StatCard>
      </div>

      {pipelines.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-700 bg-slate-900/40 px-6 py-16 text-center">
          <Workflow className="mb-3 h-10 w-10 text-slate-600" />
          <h3 className="text-lg font-semibold text-white">No pipelines yet</h3>
          <p className="mt-1 max-w-sm text-sm text-slate-400">
            Create your first DAG pipeline to run dependent and parallel tasks with live monitoring.
          </p>
          <Button variant="primary" onClick={onCreateNew} className="mt-5">
            <Plus className="h-4 w-4" />
            New Pipeline
          </Button>
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 bg-slate-950/60 text-xs font-semibold uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-5 py-3.5">Pipeline</th>
                  <th className="px-4 py-3.5">Tasks</th>
                  <th className="px-4 py-3.5">Latest Status</th>
                  <th className="px-4 py-3.5">Duration</th>
                  <th className="whitespace-nowrap px-4 py-3.5">Last Run</th>
                  <th className="px-5 py-3.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {pipelines.map((pipeline) => {
                  const latest = pipeline.latest_execution;
                  const isTriggering = runningIds.has(pipeline.id);
                  return (
                    <tr
                      key={pipeline.id}
                      onClick={() => onSelect(pipeline.id)}
                      className="cursor-pointer transition hover:bg-slate-800/40"
                    >
                      <td className="px-5 py-4">
                        <div className="font-semibold text-white">{pipeline.name}</div>
                        {pipeline.description && (
                          <div className="mt-0.5 line-clamp-1 max-w-md text-xs text-slate-400">
                            {pipeline.description}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-4">
                        <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                          {pipeline.task_count}
                        </span>
                      </td>
                      <td className="px-4 py-4">
                        <StatusBadge status={latest ? latest.status : 'IDLE'} />
                      </td>
                      <td className="px-4 py-4 font-mono text-xs text-slate-300">
                        {formatDuration(latest?.duration_ms)}
                      </td>
                      <td className="whitespace-nowrap px-4 py-4 text-xs text-slate-400">
                        {formatRelativeDate(latest?.created_at)}
                      </td>
                      <td
                        className="whitespace-nowrap px-4 py-4 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center gap-1.5">
                          <Button
                            variant="subtle"
                            onClick={() => onRun(pipeline.id)}
                            disabled={isTriggering}
                            className="px-2.5 py-1.5"
                          >
                            <Play className="h-3.5 w-3.5 fill-current" />
                            Run
                          </Button>
                          <Button
                            variant="secondary"
                            onClick={() => onEdit(pipeline.id)}
                            className="px-2.5 py-1.5 text-xs"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                            Edit
                          </Button>
                          <Button
                            variant="secondary"
                            onClick={() => onSelect(pipeline.id)}
                            className="px-2.5 py-1.5 text-xs"
                          >
                            <Eye className="h-3.5 w-3.5" />
                            Inspect
                          </Button>
                          <Button
                            variant="danger-icon"
                            onClick={() => onDelete(pipeline.id)}
                            title="Delete pipeline"
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
