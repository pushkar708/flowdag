import { useEffect, useState } from 'react';
import { subscribeEvents } from '../api';
import type { ExecutionSummary, ExecutionTask } from '../types';

interface UsePipelineEventsOptions {
  onExecutionUpdated: (summary: ExecutionSummary) => void;
  onTaskUpdated: (task: ExecutionTask) => void;
  onPipelineChanged: () => void;
}

export function usePipelineEvents(handlers: UsePipelineEventsOptions): boolean {
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const unsubscribe = subscribeEvents({
      onConnectionChange: setConnected,
      onExecutionUpdated: handlers.onExecutionUpdated,
      onTaskUpdated: handlers.onTaskUpdated,
      onPipelineChanged: handlers.onPipelineChanged,
    });
    return unsubscribe;
  }, [handlers.onExecutionUpdated, handlers.onTaskUpdated, handlers.onPipelineChanged]);

  return connected;
}
