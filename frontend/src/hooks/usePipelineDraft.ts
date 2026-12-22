import { useCallback, useEffect, useState } from 'react';
import type { DraftTask } from '../utils/dag';
import { readStorage, removeStorage, writeStorage } from '../utils/storage';

export interface PipelineDraftData {
  name: string;
  description: string;
  tasks: DraftTask[];
  updatedAt: string;
}

export function draftKeyFor(pipelineId?: string): string {
  return pipelineId ? `flowdag:draft:edit:${pipelineId}` : 'flowdag:draft:create';
}

export function usePipelineDraft(
  pipelineId: string | undefined,
  defaultData: Omit<PipelineDraftData, 'updatedAt'>,
) {
  const storageKey = draftKeyFor(pipelineId);

  const [initialState] = useState<{
    data: Omit<PipelineDraftData, 'updatedAt'>;
    restored: boolean;
  }>(() => {
    const saved = readStorage<PipelineDraftData>(storageKey);
    if (saved && Array.isArray(saved.tasks)) {
      return {
        data: {
          name: saved.name ?? '',
          description: saved.description ?? '',
          tasks: saved.tasks.map((t) => ({
            ...t,
            max_retries: typeof t.max_retries === 'number' ? t.max_retries : 0,
            fail_first_n: typeof t.fail_first_n === 'number' ? t.fail_first_n : 0,
          })),
        },
        restored: true,
      };
    }
    return { data: defaultData, restored: false };
  });

  const [name, setName] = useState(initialState.data.name);
  const [description, setDescription] = useState(initialState.data.description);
  const [tasks, setTasks] = useState<DraftTask[]>(initialState.data.tasks);
  const [draftRestored, setDraftRestored] = useState(initialState.restored);
  const [isDirty, setIsDirty] = useState(initialState.restored);

  // Persist changes to localStorage only after the user edits (or a draft is already present)
  useEffect(() => {
    if (!isDirty) return;
    const payload: PipelineDraftData = {
      name,
      description,
      tasks,
      updatedAt: new Date().toISOString(),
    };
    writeStorage(storageKey, payload);
  }, [isDirty, storageKey, name, description, tasks]);

  const updateName = useCallback((value: string) => {
    setIsDirty(true);
    setName(value);
  }, []);

  const updateDescription = useCallback((value: string) => {
    setIsDirty(true);
    setDescription(value);
  }, []);

  const updateTasks = useCallback(
    (updater: DraftTask[] | ((prev: DraftTask[]) => DraftTask[])) => {
      setIsDirty(true);
      setTasks(updater);
    },
    [],
  );

  const clearDraft = useCallback(() => {
    removeStorage(storageKey);
    setDraftRestored(false);
    setIsDirty(false);
  }, [storageKey]);

  const discardDraft = useCallback(() => {
    removeStorage(storageKey);
    setName(defaultData.name);
    setDescription(defaultData.description);
    setTasks(defaultData.tasks);
    setDraftRestored(false);
    setIsDirty(false);
  }, [storageKey, defaultData]);

  return {
    name,
    description,
    tasks,
    draftRestored,
    isDirty,
    setName: updateName,
    setDescription: updateDescription,
    setTasks: updateTasks,
    clearDraft,
    discardDraft,
  };
}
