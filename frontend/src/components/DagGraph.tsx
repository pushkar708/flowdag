import { useMemo } from 'react';
import type { TaskStatus } from '../types';
import { formatDuration } from '../utils/format';

export interface DagNodeData {
  key: string;
  name: string;
  depends_on: string[];
  layer: number;
  status?: TaskStatus;
  duration_ms?: number | null;
  configured_duration_ms?: number;
  should_fail?: boolean;
}

interface DagGraphProps {
  nodes: DagNodeData[];
  selectedKey?: string | null;
  onSelectNode?: (key: string) => void;
}

const NODE_W = 224;
const NODE_H = 76;
const COL_GAP = 68;
const ROW_GAP = 24;
const PAD_X = 24;
const PAD_Y = 24;

const STATUS_STYLE: Record<string, { stroke: string; fill: string; badge: string; dot: string }> = {
  PENDING: { stroke: '#334155', fill: '#0f172a', badge: '#94a3b8', dot: '#64748b' },
  QUEUED: { stroke: '#6366f1', fill: '#1e1b4b', badge: '#a5b4fc', dot: '#818cf8' },
  RUNNING: { stroke: '#38bdf8', fill: '#082f49', badge: '#7dd3fc', dot: '#38bdf8' },
  SUCCEEDED: { stroke: '#10b981', fill: '#062c22', badge: '#6ee7b7', dot: '#10b981' },
  FAILED: { stroke: '#f43f5e', fill: '#350a18', badge: '#fda4af', dot: '#f43f5e' },
  SKIPPED: { stroke: '#f59e0b', fill: '#2c1e06', badge: '#fcd34d', dot: '#f59e0b' },
  CANCELLED: { stroke: '#64748b', fill: '#1e293b', badge: '#cbd5e1', dot: '#94a3b8' },
  PREVIEW: { stroke: '#475569', fill: '#0f172a', badge: '#94a3b8', dot: '#64748b' },
};

const ARROW_MARKERS = [
  { id: 'arrow-default', fill: '#475569' },
  { id: 'arrow-succeeded', fill: '#10b981' },
  { id: 'arrow-failed', fill: '#f43f5e' },
];

function truncateLabel(value: string, maxLen: number): string {
  return value.length > maxLen ? `${value.slice(0, maxLen - 3)}...` : value;
}

export function DagGraph({ nodes, selectedKey, onSelectNode }: DagGraphProps) {
  const layout = useMemo(() => {
    const byLayer = new Map<number, DagNodeData[]>();
    let maxLayer = 0;

    for (const node of nodes) {
      const layer = node.layer ?? 0;
      if (layer > maxLayer) maxLayer = layer;
      const list = byLayer.get(layer) ?? [];
      list.push(node);
      byLayer.set(layer, list);
    }

    let maxRows = 1;
    for (const list of byLayer.values()) {
      if (list.length > maxRows) maxRows = list.length;
    }

    const totalHeight = Math.max(160, maxRows * NODE_H + (maxRows - 1) * ROW_GAP + PAD_Y * 2);
    const totalWidth = Math.max(
      280,
      (maxLayer + 1) * NODE_W + maxLayer * COL_GAP + PAD_X * 2,
    );

    const positions = new Map<string, { x: number; y: number; node: DagNodeData }>();
    for (const [layer, list] of byLayer.entries()) {
      const colHeight = list.length * NODE_H + (list.length - 1) * ROW_GAP;
      const startY = (totalHeight - colHeight) / 2;
      const x = PAD_X + layer * (NODE_W + COL_GAP);
      list.forEach((node, idx) => {
        positions.set(node.key, { x, y: startY + idx * (NODE_H + ROW_GAP), node });
      });
    }

    const edges: Array<{
      id: string;
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      status?: TaskStatus;
    }> = [];

    for (const node of nodes) {
      const target = positions.get(node.key);
      if (!target) continue;
      for (const dep of node.depends_on) {
        const src = positions.get(dep);
        if (!src) continue;
        edges.push({
          id: `${dep}->${node.key}`,
          x1: src.x + NODE_W,
          y1: src.y + NODE_H / 2,
          x2: target.x,
          y2: target.y + NODE_H / 2,
          status: src.node.status,
        });
      }
    }

    return { totalWidth, totalHeight, positions, edges };
  }, [nodes]);

  if (nodes.length === 0) {
    return (
      <div className="flex h-40 items-center justify-center rounded-xl border border-dashed border-slate-700 text-sm text-slate-500">
        Add tasks to preview the DAG graph
      </div>
    );
  }

  return (
    <div className="w-full overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/70 p-2">
      <svg
        viewBox={`0 0 ${layout.totalWidth} ${layout.totalHeight}`}
        className="mx-auto block h-auto max-h-[420px] w-full"
        style={{ minWidth: Math.min(layout.totalWidth, 640) }}
      >
        <defs>
          {ARROW_MARKERS.map((marker) => (
            <marker
              key={marker.id}
              id={marker.id}
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,1 L8,4 L0,7 Z" fill={marker.fill} />
            </marker>
          ))}
        </defs>

        {layout.edges.map((edge) => {
          const dx = Math.max(32, (edge.x2 - edge.x1) * 0.5);
          const d = `M ${edge.x1} ${edge.y1} C ${edge.x1 + dx} ${edge.y1}, ${edge.x2 - dx} ${edge.y2}, ${edge.x2} ${edge.y2}`;
          const stroke =
            edge.status === 'SUCCEEDED'
              ? '#10b981'
              : edge.status === 'FAILED'
                ? '#f43f5e'
                : edge.status === 'RUNNING'
                  ? '#38bdf8'
                  : '#475569';
          const marker =
            edge.status === 'SUCCEEDED'
              ? 'url(#arrow-succeeded)'
              : edge.status === 'FAILED'
                ? 'url(#arrow-failed)'
                : 'url(#arrow-default)';

          return (
            <path
              key={edge.id}
              d={d}
              fill="none"
              stroke={stroke}
              strokeWidth={edge.status === 'SUCCEEDED' || edge.status === 'RUNNING' ? 2.2 : 1.6}
              strokeOpacity={0.85}
              markerEnd={marker}
            />
          );
        })}

        {Array.from(layout.positions.values()).map(({ x, y, node }) => {
          const st = STATUS_STYLE[node.status ?? 'PREVIEW'] ?? STATUS_STYLE.PREVIEW;
          const isSelected = selectedKey === node.key;
          const subtitle =
            node.status === undefined
              ? node.should_fail
                ? 'Configured to fail'
                : `~${formatDuration(node.configured_duration_ms)}`
              : node.status === 'CANCELLED' || node.status === 'FAILED'
                ? node.duration_ms !== null && node.duration_ms !== undefined
                  ? `${node.status} - ${formatDuration(node.duration_ms)}`
                  : node.status
                : node.duration_ms !== null && node.duration_ms !== undefined
                  ? formatDuration(node.duration_ms)
                  : node.status === 'RUNNING'
                    ? 'Running...'
                    : node.status;

          return (
            <g
              key={node.key}
              transform={`translate(${x}, ${y})`}
              onClick={() => onSelectNode?.(node.key)}
              className={onSelectNode ? 'cursor-pointer' : undefined}
            >
              <rect
                width={NODE_W}
                height={NODE_H}
                rx={10}
                fill={st.fill}
                stroke={isSelected ? '#e2e8f0' : st.stroke}
                strokeWidth={isSelected ? 2.5 : 1.6}
                strokeDasharray={node.status === 'RUNNING' ? '6 3' : undefined}
              />
              <circle cx={16} cy={23} r={5} fill={st.dot} />
              <text x={28} y={27} fill="#f8fafc" fontSize={12.5} fontWeight={600}>
                {truncateLabel(node.name, 26)}
              </text>
              <text
                x={14}
                y={46}
                fill="#94a3b8"
                fontSize={10.5}
                fontFamily="ui-monospace, monospace"
              >
                {truncateLabel(node.key, 28)}
              </text>
              <text
                x={14}
                y={63}
                fill={node.should_fail && node.status === undefined ? '#fda4af' : st.badge}
                fontSize={10.5}
                fontWeight={500}
              >
                {subtitle}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
