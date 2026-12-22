from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass

from app.models import TaskInput


class DAGValidationError(ValueError):
    """Raised when a pipeline task graph is invalid."""

    def __init__(self, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


@dataclass(frozen=True)
class NormalizedTask:
    key: str
    name: str
    depends_on: list[str]
    duration_ms: int
    max_retries: int
    should_fail: bool
    fail_first_n: int
    error_message: str | None
    layer: int


def slugify_key(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "task"


def _find_cycle(keys: list[str], deps_map: dict[str, list[str]]) -> list[str]:
    """Return one cycle path as a list of keys ending with the repeated start key."""
    # 0 = unvisited, 1 = visiting, 2 = done
    state: dict[str, int] = {k: 0 for k in keys}
    stack: list[str] = []

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for dep in deps_map.get(node, []):
            dep_state = state.get(dep, 0)
            if dep_state == 0:
                found = dfs(dep)
                if found:
                    return found
            elif dep_state == 1:
                idx = stack.index(dep)
                return stack[idx:] + [dep]
        stack.pop()
        state[node] = 2
        return None

    for k in keys:
        if state[k] == 0:
            cycle = dfs(k)
            if cycle:
                return cycle
    return []


def compute_topological_order_and_layers(
    keys: list[str],
    deps_map: dict[str, list[str]],
) -> tuple[list[str], dict[str, int]]:
    """Use Kahn's algorithm to validate acyclicity, compute topological order and layers."""
    in_degree: dict[str, int] = {k: len(deps_map.get(k, [])) for k in keys}
    downstream: dict[str, list[str]] = {k: [] for k in keys}
    for key, deps in deps_map.items():
        for dep in deps:
            downstream[dep].append(key)

    queue: deque[str] = deque(k for k in keys if in_degree[k] == 0)
    layers: dict[str, int] = {k: 0 for k in keys if in_degree[k] == 0}
    topo_order: list[str] = []

    while queue:
        current = queue.popleft()
        topo_order.append(current)
        current_layer = layers[current]
        for nxt in downstream[current]:
            layers[nxt] = max(layers.get(nxt, 0), current_layer + 1)
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(topo_order) != len(keys):
        cycle = _find_cycle(keys, deps_map)
        if cycle:
            cycle_str = " -> ".join(cycle)
            raise DAGValidationError(
                f"Pipeline contains a circular dependency: {cycle_str}",
                details=[f"Cycle: {cycle_str}"],
            )
        raise DAGValidationError("Pipeline contains a circular dependency.")

    return topo_order, layers


def build_downstream_map(
    keys: list[str],
    deps_map: dict[str, list[str]],
) -> dict[str, list[str]]:
    downstream: dict[str, list[str]] = {k: [] for k in keys}
    for key, deps in deps_map.items():
        for dep in deps:
            if dep in downstream:
                downstream[dep].append(key)
    return downstream


def get_transitive_dependents(
    start_key: str,
    downstream_map: dict[str, list[str]],
) -> list[str]:
    visited: set[str] = set()
    order: list[str] = []
    queue: deque[str] = deque(downstream_map.get(start_key, []))
    while queue:
        node = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        order.append(node)
        for nxt in downstream_map.get(node, []):
            if nxt not in visited:
                queue.append(nxt)
    return order


def validate_and_normalize_dag(tasks: list[TaskInput]) -> tuple[list[NormalizedTask], list[str]]:
    """Validate task definitions and dependency graph.

    Returns (normalized_tasks, topological_order_keys).
    Raises DAGValidationError on any invalid input.
    """
    if not tasks:
        raise DAGValidationError("Pipeline must contain at least one task.")

    keys: list[str] = []
    seen_keys: set[str] = set()
    raw_by_key: dict[str, TaskInput] = {}
    errors: list[str] = []

    for idx, task in enumerate(tasks):
        name = task.name.strip()
        if not name:
            errors.append(f"Task #{idx + 1} must have a non-empty name.")
            continue

        key = (task.key or "").strip() or slugify_key(name)
        if key in seen_keys:
            errors.append(f"Duplicate task key '{key}' (task '{name}').")
            continue

        seen_keys.add(key)
        keys.append(key)
        raw_by_key[key] = task

    if errors:
        raise DAGValidationError(errors[0], details=errors)

    deps_map: dict[str, list[str]] = {}
    for key in keys:
        task = raw_by_key[key]
        deduped_deps: list[str] = []
        for dep in task.depends_on:
            dep_clean = dep.strip()
            if not dep_clean:
                continue
            if dep_clean == key:
                errors.append(f"Task '{key}' cannot depend on itself.")
                continue
            if dep_clean not in seen_keys:
                errors.append(
                    f"Task '{key}' depends on unknown task '{dep_clean}'."
                )
                continue
            if dep_clean not in deduped_deps:
                deduped_deps.append(dep_clean)
        deps_map[key] = deduped_deps

    if errors:
        raise DAGValidationError(errors[0], details=errors)

    topo_order, layers = compute_topological_order_and_layers(keys, deps_map)

    normalized: list[NormalizedTask] = []
    for key in keys:
        task = raw_by_key[key]
        normalized.append(
            NormalizedTask(
                key=key,
                name=task.name.strip(),
                depends_on=deps_map[key],
                duration_ms=task.duration_ms,
                max_retries=task.max_retries,
                should_fail=task.should_fail,
                fail_first_n=task.fail_first_n,
                error_message=task.error_message.strip() if task.error_message else None,
                layer=layers[key],
            )
        )

    return normalized, topo_order
