export type View =
  | { kind: 'list' }
  | { kind: 'create' }
  | { kind: 'edit'; pipelineId: string }
  | { kind: 'pipeline'; pipelineId: string; executionId?: string };

export function parseHashRoute(hash: string): View {
  const clean = hash.replace(/^#\/?/, '').trim();
  if (!clean) return { kind: 'list' };

  const parts = clean.split('/').filter(Boolean);
  if (parts[0] === 'pipelines') {
    if (parts[1] === 'new' && parts.length === 2) {
      return { kind: 'create' };
    }
    const pipelineId = parts[1];
    if (!pipelineId) return { kind: 'list' };

    if (parts[2] === 'edit') {
      return { kind: 'edit', pipelineId };
    }
    if (parts[2] === 'executions' && parts[3]) {
      return { kind: 'pipeline', pipelineId, executionId: parts[3] };
    }
    return { kind: 'pipeline', pipelineId };
  }

  return { kind: 'list' };
}

export function formatHashRoute(view: View): string {
  switch (view.kind) {
    case 'list':
      return '#/';
    case 'create':
      return '#/pipelines/new';
    case 'edit':
      return `#/pipelines/${encodeURIComponent(view.pipelineId)}/edit`;
    case 'pipeline':
      if (view.executionId) {
        return `#/pipelines/${encodeURIComponent(view.pipelineId)}/executions/${encodeURIComponent(view.executionId)}`;
      }
      return `#/pipelines/${encodeURIComponent(view.pipelineId)}`;
  }
}
