import { useMemo, useState } from 'react';
import { ArrowLeft, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { api } from '../api';
import { usePipelineDraft } from '../hooks/usePipelineDraft';
import type { PipelineDetail } from '../types';
import { computePreviewNodes, slugify, type DraftTask } from '../utils/dag';
import { DagGraph } from './DagGraph';
import { AlertBanner } from './ui/AlertBanner';
import { Button } from './ui/Button';
import { SectionCard } from './ui/SectionCard';

function makeDraftTask(index: number, overrides: Partial<DraftTask> = {}): DraftTask {
  const name = overrides.name ?? `Task ${index}`;
  return {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    name,
    key: overrides.key ?? slugify(name),
    depends_on: overrides.depends_on ?? [],
    duration_ms: overrides.duration_ms ?? 1200,
    max_retries: overrides.max_retries ?? 0,
    should_fail: overrides.should_fail ?? false,
    fail_first_n: overrides.fail_first_n ?? 0,
    error_message: overrides.error_message ?? '',
  };
}

const INITIAL_TASKS: DraftTask[] = [
  makeDraftTask(1, { name: 'Extract Data', key: 'extract_data', duration_ms: 900 }),
  makeDraftTask(2, {
    name: 'Transform A',
    key: 'transform_a',
    depends_on: ['extract_data'],
    duration_ms: 1400,
  }),
  makeDraftTask(3, {
    name: 'Transform B',
    key: 'transform_b',
    depends_on: ['extract_data'],
    duration_ms: 1200,
  }),
  makeDraftTask(4, {
    name: 'Load Results',
    key: 'load_results',
    depends_on: ['transform_a', 'transform_b'],
    duration_ms: 900,
  }),
];

interface PipelineFormProps {
  initialPipeline?: PipelineDetail;
  onCancel: () => void;
  onSaved: (pipeline: PipelineDetail) => void;
}

export function PipelineForm({ initialPipeline, onCancel, onSaved }: PipelineFormProps) {
  const isEditing = Boolean(initialPipeline);
  const defaultData = useMemo(
    () =>
      initialPipeline
        ? {
            name: initialPipeline.name,
            description: initialPipeline.description,
            tasks: initialPipeline.tasks.map((t, idx) => ({
              id: `${t.id || idx}`,
              name: t.name,
              key: t.key,
              depends_on: [...t.depends_on],
              duration_ms: t.duration_ms,
              max_retries: t.max_retries ?? 0,
              should_fail: t.should_fail,
              fail_first_n: t.fail_first_n ?? 0,
              error_message: t.error_message ?? '',
            })),
          }
        : { name: '', description: '', tasks: INITIAL_TASKS },
    [initialPipeline],
  );

  const {
    name,
    description,
    tasks,
    draftRestored,
    isDirty,
    setName,
    setDescription,
    setTasks,
    clearDraft,
    discardDraft,
  } = usePipelineDraft(initialPipeline?.id, defaultData);

  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const previewNodes = useMemo(() => computePreviewNodes(tasks), [tasks]);

  const updateTask = (id: string, patch: Partial<DraftTask>) => {
    setTasks((prev) => prev.map((t) => (t.id === id ? { ...t, ...patch } : t)));
  };

  const handleNameChange = (id: string, newName: string) => {
    setTasks((prev) => {
      const target = prev.find((t) => t.id === id);
      if (!target) return prev;

      const oldKey = target.key;
      const shouldUpdateKey = oldKey === slugify(target.name) || oldKey === '';
      const newKey = shouldUpdateKey ? slugify(newName) : oldKey;

      return prev.map((t) => {
        if (t.id === id) return { ...t, name: newName, key: newKey };
        if (shouldUpdateKey && oldKey !== newKey && t.depends_on.includes(oldKey)) {
          return {
            ...t,
            depends_on: t.depends_on.map((d) => (d === oldKey ? newKey : d)),
          };
        }
        return t;
      });
    });
  };

  const toggleDependency = (taskId: string, depKey: string) => {
    setTasks((prev) =>
      prev.map((t) => {
        if (t.id !== taskId) return t;
        const exists = t.depends_on.includes(depKey);
        return {
          ...t,
          depends_on: exists
            ? t.depends_on.filter((d) => d !== depKey)
            : [...t.depends_on, depKey],
        };
      }),
    );
  };

  const removeTask = (id: string) => {
    setTasks((prev) => {
      const removed = prev.find((t) => t.id === id);
      return prev
        .filter((t) => t.id !== id)
        .map((t) =>
          removed
            ? { ...t, depends_on: t.depends_on.filter((d) => d !== removed.key) }
            : t,
        );
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError('Please enter a pipeline name.');
      return;
    }
    if (tasks.length === 0) {
      setError('Please add at least one task.');
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        name: name.trim(),
        description: description.trim(),
        tasks: tasks.map((t) => ({
          key: t.key.trim() || undefined,
          name: t.name.trim(),
          depends_on: t.depends_on,
          duration_ms: Number(t.duration_ms) || 0,
          max_retries: Math.max(0, Math.min(5, Number(t.max_retries) || 0)),
          should_fail: t.should_fail,
          fail_first_n: Math.max(0, Math.min(5, Number(t.fail_first_n) || 0)),
          error_message: t.should_fail || t.fail_first_n > 0 ? t.error_message.trim() || undefined : undefined,
        })),
      };
      const saved = initialPipeline
        ? await api.updatePipeline(initialPipeline.id, payload)
        : await api.createPipeline(payload);
      clearDraft();
      onSaved(saved);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : `Failed to ${isEditing ? 'update' : 'create'} pipeline.`,
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = () => {
    clearDraft();
    onCancel();
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <button
          type="button"
          onClick={handleCancel}
          className="inline-flex items-center gap-1.5 text-sm text-slate-400 transition hover:text-slate-100"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to pipelines
        </button>
        <div className="flex items-center gap-3">
          {isDirty && (
            <span className="hidden text-xs text-slate-400 sm:inline">
              {draftRestored ? 'Unsaved draft restored' : 'Draft saved locally'}
            </span>
          )}
          <Button variant="secondary" onClick={handleCancel}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" disabled={submitting}>
            {submitting
              ? isEditing
                ? 'Saving...'
                : 'Creating...'
              : isEditing
                ? 'Save Changes'
                : 'Create Pipeline'}
          </Button>
        </div>
      </div>

      {draftRestored && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
          <span>
            Restored your unsaved changes from this browser. Reloading keeps your edits until you save or discard.
          </span>
          <Button
            variant="secondary"
            onClick={discardDraft}
            className="border-amber-500/40 bg-amber-950/50 px-3 py-1.5 text-xs text-amber-100 hover:bg-amber-900/60"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Discard Draft
          </Button>
        </div>
      )}

      {error && <AlertBanner message={error} />}

      <SectionCard title="Pipeline Details">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-slate-400">
              Pipeline Name *
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., Nightly Analytics ETL"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-slate-400">
              Description
            </label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional summary of what this workflow does"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Live DAG Preview"
        rightSlot={
          <span className="text-xs text-slate-400">
            {tasks.length} task{tasks.length === 1 ? '' : 's'}
          </span>
        }
      >
        <DagGraph nodes={previewNodes} />
      </SectionCard>

      <SectionCard
        title="Tasks and Dependencies"
        rightSlot={
          <Button
            variant="subtle"
            onClick={() => setTasks((prev) => [...prev, makeDraftTask(prev.length + 1)])}
          >
            <Plus className="h-3.5 w-3.5" />
            Add Task
          </Button>
        }
      >
        <div className="space-y-3">
          {tasks.map((task, idx) => {
            const otherTasks = tasks.filter((t) => t.id !== task.id && t.key.trim() !== '');
            return (
              <div
                key={task.id}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-4"
              >
                <div className="grid gap-3 md:grid-cols-12 md:items-end">
                  <div className="md:col-span-4">
                    <label className="mb-1 block text-xs text-slate-400">
                      Task #{idx + 1} Name
                    </label>
                    <input
                      type="text"
                      value={task.name}
                      onChange={(e) => handleNameChange(task.id, e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
                    />
                  </div>
                  <div className="md:col-span-3">
                    <label className="mb-1 block text-xs text-slate-400">Key (unique ID)</label>
                    <input
                      type="text"
                      value={task.key}
                      onChange={(e) => updateTask(task.id, { key: slugify(e.target.value) })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block text-xs text-slate-400">Duration (ms)</label>
                    <input
                      type="number"
                      min={0}
                      max={60000}
                      step={1}
                      value={task.duration_ms}
                      onChange={(e) =>
                        updateTask(task.id, { duration_ms: Number(e.target.value) })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
                    />
                  </div>
                  <div className="flex items-center justify-end gap-2 md:col-span-3">
                    <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                      <input
                        type="checkbox"
                        checked={task.should_fail}
                        onChange={(e) =>
                          updateTask(task.id, { should_fail: e.target.checked })
                        }
                        className="h-4 w-4 rounded border-slate-600 bg-slate-900 accent-rose-500"
                      />
                      Always fail
                    </label>
                    <Button
                      variant="danger-icon"
                      onClick={() => removeTask(task.id)}
                      disabled={tasks.length === 1}
                      title="Remove task"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-4">
                  <div className="flex items-center gap-2">
                    <label className="text-xs text-slate-400">Max retries</label>
                    <input
                      type="number"
                      min={0}
                      max={5}
                      step={1}
                      value={task.max_retries}
                      onChange={(e) =>
                        updateTask(task.id, { max_retries: Number(e.target.value) })
                      }
                      title="Max automatic retries (0 to 5)"
                      className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                    />
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="text-xs text-slate-400">Fail first N attempts</label>
                    <input
                      type="number"
                      min={0}
                      max={5}
                      step={1}
                      value={task.fail_first_n}
                      onChange={(e) =>
                        updateTask(task.id, { fail_first_n: Number(e.target.value) })
                      }
                      title="Fail first N attempts before succeeding (to test retries)"
                      className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                    />
                  </div>
                </div>

                {(task.should_fail || task.fail_first_n > 0) && (
                  <div className="mt-3">
                    <input
                      type="text"
                      value={task.error_message}
                      onChange={(e) =>
                        updateTask(task.id, { error_message: e.target.value })
                      }
                      placeholder="Custom failure message (optional)"
                      className="w-full rounded-lg border border-rose-500/30 bg-rose-950/30 px-3 py-1.5 text-xs text-rose-100 placeholder-rose-300/50 focus:border-rose-400 focus:outline-none"
                    />
                  </div>
                )}

                {otherTasks.length > 0 && (
                  <div className="mt-3 flex flex-wrap items-center gap-1.5">
                    <span className="mr-1 text-xs text-slate-500">Depends on:</span>
                    {otherTasks.map((other) => {
                      const active = task.depends_on.includes(other.key);
                      return (
                        <button
                          key={other.id}
                          type="button"
                          onClick={() => toggleDependency(task.id, other.key)}
                          className={`rounded-full border px-2.5 py-0.5 text-xs transition ${
                            active
                              ? 'border-sky-500/60 bg-sky-500/20 text-sky-200'
                              : 'border-slate-700 bg-slate-900 text-slate-400 hover:border-slate-500 hover:text-slate-200'
                          }`}
                        >
                          {other.name || other.key}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </SectionCard>
    </form>
  );
}
