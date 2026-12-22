import type {
  ExecutionDetail,
  ExecutionSummary,
  ExecutionTask,
  PipelineCreatePayload,
  PipelineDetail,
  PipelineSummary,
} from './types';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.error === 'string') {
        message = body.error;
      } else if (typeof body?.detail === 'string') {
        message = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        message = body.detail[0].msg;
      }
    } catch {
      // Ignore non-JSON error responses
    }
    throw new Error(message);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  listPipelines: () => request<PipelineSummary[]>('/api/pipelines'),
  getPipeline: (id: string) => request<PipelineDetail>(`/api/pipelines/${id}`),
  createPipeline: (payload: PipelineCreatePayload) =>
    request<PipelineDetail>('/api/pipelines', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updatePipeline: (id: string, payload: PipelineCreatePayload) =>
    request<PipelineDetail>(`/api/pipelines/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deletePipeline: (id: string) =>
    request<void>(`/api/pipelines/${id}`, { method: 'DELETE' }),
  triggerExecution: (pipelineId: string) =>
    request<ExecutionDetail>(`/api/pipelines/${pipelineId}/executions`, {
      method: 'POST',
    }),
  getExecution: (executionId: string) =>
    request<ExecutionDetail>(`/api/executions/${executionId}`),
  cancelExecution: (executionId: string) =>
    request<ExecutionDetail>(`/api/executions/${executionId}/cancel`, {
      method: 'POST',
    }),
};

export interface SSEHandlers {
  onConnectionChange: (connected: boolean) => void;
  onExecutionUpdated: (execution: ExecutionSummary) => void;
  onTaskUpdated: (task: ExecutionTask) => void;
  onPipelineChanged: () => void;
}

export function subscribeEvents(handlers: SSEHandlers): () => void {
  const source = new EventSource('/api/events');

  source.onopen = () => handlers.onConnectionChange(true);
  source.onerror = () => handlers.onConnectionChange(false);

  source.addEventListener('execution.updated', (event) => {
    try {
      handlers.onExecutionUpdated(
        JSON.parse((event as MessageEvent).data) as ExecutionSummary,
      );
    } catch {
      // Ignore malformed event payload
    }
  });

  source.addEventListener('task.updated', (event) => {
    try {
      handlers.onTaskUpdated(
        JSON.parse((event as MessageEvent).data) as ExecutionTask,
      );
    } catch {
      // Ignore malformed event payload
    }
  });

  source.addEventListener('pipeline.created', () => handlers.onPipelineChanged());
  source.addEventListener('pipeline.updated', () => handlers.onPipelineChanged());
  source.addEventListener('pipeline.deleted', () => handlers.onPipelineChanged());

  return () => source.close();
}
