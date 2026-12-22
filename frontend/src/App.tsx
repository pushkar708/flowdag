import { useCallback, useEffect, useRef, useState } from 'react';
import { GitFork, Plus, Wifi, WifiOff } from 'lucide-react';
import { api } from './api';
import { ExecutionView } from './components/ExecutionView';
import { PipelineForm } from './components/PipelineForm';
import { PipelineList } from './components/PipelineList';
import { AlertBanner } from './components/ui/AlertBanner';
import { Button } from './components/ui/Button';
import { usePipelineEvents } from './hooks/usePipelineEvents';
import type {
  ExecutionDetail,
  ExecutionSummary,
  ExecutionTask,
  PipelineDetail,
  PipelineSummary,
} from './types';
import { formatHashRoute, parseHashRoute, type View } from './utils/route';

export function App() {
  const [view, setViewState] = useState<View>(() => parseHashRoute(window.location.hash));
  const [pipelines, setPipelines] = useState<PipelineSummary[]>([]);
  const [activePipeline, setActivePipeline] = useState<PipelineDetail | null>(null);
  const [activeExecution, setActiveExecution] = useState<ExecutionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [runningIds, setRunningIds] = useState<Set<string>>(new Set());
  const [cancellingIds, setCancellingIds] = useState<Set<string>>(new Set());

  const setView = useCallback((next: View, options?: { replace?: boolean }) => {
    setViewState(next);
    const targetHash = formatHashRoute(next);
    if (window.location.hash !== targetHash) {
      if (options?.replace) {
        window.history.replaceState(null, '', targetHash);
      } else {
        window.location.hash = targetHash;
      }
    }
  }, []);

  const activeExecutionRef = useRef<ExecutionDetail | null>(null);
  activeExecutionRef.current = activeExecution;

  const activePipelineRef = useRef<PipelineDetail | null>(null);
  activePipelineRef.current = activePipeline;

  const refreshPipelines = useCallback(async () => {
    try {
      setPipelines(await api.listPipelines());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load pipelines.');
    } finally {
      setLoading(false);
    }
  }, []);

  const loadPipelineDetail = useCallback(
    async (pipelineId: string, preferredExecutionId?: string) => {
      try {
        const detail = await api.getPipeline(pipelineId);
        setActivePipeline(detail);
        const targetExecId = preferredExecutionId ?? detail.executions[0]?.id;
        setActiveExecution(targetExecId ? await api.getExecution(targetExecId) : null);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load pipeline.');
      }
    },
    [],
  );

  useEffect(() => {
    void refreshPipelines();
  }, [refreshPipelines]);

  // Keep view synced with browser Back/Forward buttons and restore data on refresh
  useEffect(() => {
    const hydrateView = (route: View) => {
      if (route.kind === 'pipeline') {
        void loadPipelineDetail(route.pipelineId, route.executionId);
      } else if (route.kind === 'edit') {
        void loadPipelineDetail(route.pipelineId);
      }
    };

    hydrateView(parseHashRoute(window.location.hash));

    const onHashChange = () => {
      const next = parseHashRoute(window.location.hash);
      setViewState(next);
      hydrateView(next);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, [loadPipelineDetail]);

  const handleExecutionUpdated = useCallback((summary: ExecutionSummary) => {
    setPipelines((prev) =>
      prev.map((p) => {
        if (p.id !== summary.pipeline_id) return p;
        const latest = p.latest_execution;
        if (!latest || latest.id === summary.id || summary.created_at >= latest.created_at) {
          return { ...p, latest_execution: summary };
        }
        return p;
      }),
    );

    if (activePipelineRef.current?.id === summary.pipeline_id) {
      setActivePipeline((prev) => {
        if (!prev || prev.id !== summary.pipeline_id) return prev;
        const exists = prev.executions.some((e) => e.id === summary.id);
        const executions = exists
          ? prev.executions.map((e) => (e.id === summary.id ? summary : e))
          : [summary, ...prev.executions];
        return { ...prev, executions };
      });
    }

    if (activeExecutionRef.current?.id === summary.id) {
      setActiveExecution((prev) =>
        prev && prev.id === summary.id ? { ...prev, ...summary } : prev,
      );
    }
  }, []);

  const handleTaskUpdated = useCallback((updatedTask: ExecutionTask) => {
    if (activeExecutionRef.current?.id !== updatedTask.execution_id) return;
    setActiveExecution((prev) => {
      if (!prev || prev.id !== updatedTask.execution_id) return prev;
      return {
        ...prev,
        tasks: prev.tasks.map((t) =>
          t.task_key === updatedTask.task_key ? updatedTask : t,
        ),
      };
    });
  }, []);

  const connected = usePipelineEvents({
    onExecutionUpdated: handleExecutionUpdated,
    onTaskUpdated: handleTaskUpdated,
    onPipelineChanged: refreshPipelines,
  });

  const handleOpenPipeline = async (pipelineId: string, executionId?: string) => {
    setView({ kind: 'pipeline', pipelineId, executionId });
    await loadPipelineDetail(pipelineId, executionId);
  };

  const handleEditPipeline = async (pipelineId: string) => {
    setActivePipeline(null);
    setView({ kind: 'edit', pipelineId });
    await loadPipelineDetail(pipelineId);
  };

  const handleRunPipeline = async (pipelineId: string) => {
    setRunningIds((prev) => new Set(prev).add(pipelineId));
    try {
      const execution = await api.triggerExecution(pipelineId);
      setView({ kind: 'pipeline', pipelineId, executionId: execution.id });
      setActivePipeline(await api.getPipeline(pipelineId));
      setActiveExecution(execution);
      void refreshPipelines();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to trigger execution.');
    } finally {
      setRunningIds((prev) => {
        const next = new Set(prev);
        next.delete(pipelineId);
        return next;
      });
    }
  };

  const handleDeletePipeline = async (pipelineId: string) => {
    const target = pipelines.find((p) => p.id === pipelineId);
    const label = target ? `"${target.name}"` : 'this pipeline';
    if (!window.confirm(`Delete ${label} and its execution history?`)) {
      return;
    }
    try {
      await api.deletePipeline(pipelineId);
      if (view.kind === 'pipeline' && view.pipelineId === pipelineId) {
        setView({ kind: 'list' });
        setActivePipeline(null);
        setActiveExecution(null);
      }
      await refreshPipelines();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete pipeline.');
    }
  };

  const handleCancelExecution = async (executionId: string) => {
    setCancellingIds((prev) => new Set(prev).add(executionId));
    try {
      const updated = await api.cancelExecution(executionId);
      setActiveExecution(updated);
      void refreshPipelines();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel execution.');
    } finally {
      setCancellingIds((prev) => {
        const next = new Set(prev);
        next.delete(executionId);
        return next;
      });
    }
  };

  const handleSelectExecution = async (executionId: string) => {
    try {
      setActiveExecution(await api.getExecution(executionId));
      if (activePipeline) {
        setView({ kind: 'pipeline', pipelineId: activePipeline.id, executionId });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load execution.');
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <button
            onClick={() => {
              setView({ kind: 'list' });
              void refreshPipelines();
            }}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-500/15 text-sky-400 ring-1 ring-inset ring-sky-500/35">
              <GitFork className="h-5 w-5" />
            </div>
            <div>
              <div className="text-base font-bold tracking-tight text-white">FlowDAG</div>
              <div className="text-[11px] text-slate-400">Pipeline Workflow Automation</div>
            </div>
          </button>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${
                connected
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              }`}
              title={
                connected ? 'Connected to live SSE stream' : 'Reconnecting to live stream...'
              }
            >
              {connected ? (
                <>
                  <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
                  <Wifi className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Live</span>
                </>
              ) : (
                <>
                  <WifiOff className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Reconnecting</span>
                </>
              )}
            </span>

            {view.kind !== 'create' && view.kind !== 'edit' && (
              <Button variant="primary" onClick={() => setView({ kind: 'create' })}>
                <Plus className="h-4 w-4" />
                New Pipeline
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {error && <AlertBanner message={error} className="mb-5" />}

        {loading && view.kind === 'list' ? (
          <div className="py-20 text-center text-sm text-slate-400">Loading pipelines...</div>
        ) : view.kind === 'list' ? (
          <PipelineList
            pipelines={pipelines}
            runningIds={runningIds}
            onCreateNew={() => setView({ kind: 'create' })}
            onSelect={(id) => void handleOpenPipeline(id)}
            onEdit={(id) => void handleEditPipeline(id)}
            onRun={(id) => void handleRunPipeline(id)}
            onDelete={(id) => void handleDeletePipeline(id)}
          />
        ) : view.kind === 'create' ? (
          <PipelineForm
            onCancel={() => setView({ kind: 'list' })}
            onSaved={(created) => {
              void refreshPipelines();
              void handleOpenPipeline(created.id);
            }}
          />
        ) : view.kind === 'edit' ? (
          activePipeline && activePipeline.id === view.pipelineId ? (
            <PipelineForm
              initialPipeline={activePipeline}
              onCancel={() => void handleOpenPipeline(activePipeline.id)}
              onSaved={(updated) => {
                void refreshPipelines();
                void handleOpenPipeline(updated.id);
              }}
            />
          ) : (
            <div className="py-20 text-center text-sm text-slate-400">
              Loading pipeline editor...
            </div>
          )
        ) : activePipeline ? (
          <ExecutionView
            pipeline={activePipeline}
            execution={activeExecution}
            triggering={runningIds.has(activePipeline.id)}
            cancelling={activeExecution ? cancellingIds.has(activeExecution.id) : false}
            onBack={() => {
              setView({ kind: 'list' });
              void refreshPipelines();
            }}
            onEdit={() => void handleEditPipeline(activePipeline.id)}
            onRun={() => void handleRunPipeline(activePipeline.id)}
            onCancelExecution={() => {
              if (activeExecution) void handleCancelExecution(activeExecution.id);
            }}
            onDelete={() => void handleDeletePipeline(activePipeline.id)}
            onSelectExecution={(exId) => void handleSelectExecution(exId)}
          />
        ) : (
          <div className="py-20 text-center text-sm text-slate-400">
            Loading pipeline details...
          </div>
        )}
      </main>
    </div>
  );
}
