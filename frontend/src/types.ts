export type ExecutionStatus = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED';

export type TaskStatus =
  | 'PENDING'
  | 'QUEUED'
  | 'RUNNING'
  | 'SUCCEEDED'
  | 'FAILED'
  | 'SKIPPED'
  | 'CANCELLED';

export interface PipelineTask {
  id: string;
  key: string;
  name: string;
  depends_on: string[];
  duration_ms: number;
  max_retries: number;
  should_fail: boolean;
  fail_first_n: number;
  error_message: string | null;
  layer: number;
}

export interface ExecutionSummary {
  id: string;
  pipeline_id: string;
  pipeline_name: string | null;
  status: ExecutionStatus;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  error_summary: string | null;
}

export interface ExecutionTask {
  id: string;
  execution_id: string;
  task_key: string;
  task_name: string;
  depends_on: string[];
  status: TaskStatus;
  layer: number;
  attempt: number;
  max_retries: number;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  configured_duration_ms: number;
  should_fail: boolean;
  fail_first_n: number;
  error_message: string | null;
}

export interface ExecutionDetail extends ExecutionSummary {
  tasks: ExecutionTask[];
}

export interface PipelineSummary {
  id: string;
  name: string;
  description: string;
  task_count: number;
  created_at: string;
  updated_at: string;
  latest_execution: ExecutionSummary | null;
}

export interface PipelineDetail {
  id: string;
  name: string;
  description: string;
  created_at: string;
  updated_at: string;
  tasks: PipelineTask[];
  executions: ExecutionSummary[];
}

export interface TaskInputPayload {
  key?: string;
  name: string;
  depends_on: string[];
  duration_ms: number;
  max_retries: number;
  should_fail: boolean;
  fail_first_n: number;
  error_message?: string;
}

export interface PipelineCreatePayload {
  name: string;
  description: string;
  tasks: TaskInputPayload[];
}
