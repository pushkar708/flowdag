import type { DagNodeData } from '../components/DagGraph';

export interface DraftTask {
  id: string;
  name: string;
  key: string;
  depends_on: string[];
  duration_ms: number;
  max_retries: number;
  should_fail: boolean;
  fail_first_n: number;
  error_message: string;
}

export function slugify(name: string): string {
  return (
    name
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '') || 'task'
  );
}

export function computePreviewNodes(tasks: DraftTask[]): DagNodeData[] {
  const byKey = new Map<string, DraftTask>();
  for (const task of tasks) {
    if (task.key.trim()) {
      byKey.set(task.key, task);
    }
  }

  const memo = new Map<string, number>();
  const getLayer = (key: string, visiting = new Set<string>()): number => {
    if (memo.has(key)) return memo.get(key)!;
    if (visiting.has(key)) return 0; // Guard against cycles while editing
    visiting.add(key);

    const task = byKey.get(key);
    if (!task || task.depends_on.length === 0) {
      memo.set(key, 0);
      return 0;
    }

    const validDeps = task.depends_on.filter((dep) => byKey.has(dep));
    const layer =
      validDeps.length === 0
        ? 0
        : Math.max(...validDeps.map((dep) => getLayer(dep, new Set(visiting)) + 1));

    memo.set(key, layer);
    return layer;
  };

  return tasks
    .filter((task) => task.key.trim() !== '')
    .map((task) => ({
      key: task.key,
      name: task.name || task.key,
      depends_on: task.depends_on.filter((dep) => byKey.has(dep)),
      layer: getLayer(task.key),
      configured_duration_ms: task.duration_ms,
      should_fail: task.should_fail,
    }));
}
