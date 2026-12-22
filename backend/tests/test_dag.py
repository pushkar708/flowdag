import pytest

from app.dag import DAGValidationError, validate_and_normalize_dag
from app.models import TaskInput


def test_linear_chain_layers_and_order():
    tasks = [
        TaskInput(key="extract", name="Extract"),
        TaskInput(key="transform", name="Transform", depends_on=["extract"]),
        TaskInput(key="load", name="Load", depends_on=["transform"]),
    ]
    normalized, topo = validate_and_normalize_dag(tasks)
    assert topo == ["extract", "transform", "load"]
    layers = {t.key: t.layer for t in normalized}
    assert layers == {"extract": 0, "transform": 1, "load": 2}


def test_diamond_dag_parallel_layer():
    tasks = [
        TaskInput(key="a", name="A"),
        TaskInput(key="b", name="B", depends_on=["a"]),
        TaskInput(key="c", name="C", depends_on=["a"]),
        TaskInput(key="d", name="D", depends_on=["b", "c"]),
    ]
    normalized, topo = validate_and_normalize_dag(tasks)
    layers = {t.key: t.layer for t in normalized}
    assert layers == {"a": 0, "b": 1, "c": 1, "d": 2}
    assert topo[0] == "a"
    assert topo[-1] == "d"


def test_auto_slugifies_keys_when_omitted():
    tasks = [
        TaskInput(name="Fetch Data"),
        TaskInput(name="Train Model", depends_on=["fetch_data"]),
    ]
    normalized, _ = validate_and_normalize_dag(tasks)
    assert [t.key for t in normalized] == ["fetch_data", "train_model"]


def test_rejects_empty_tasks():
    with pytest.raises(DAGValidationError, match="at least one task"):
        validate_and_normalize_dag([])


def test_rejects_duplicate_keys():
    tasks = [
        TaskInput(key="dup", name="First"),
        TaskInput(key="dup", name="Second"),
    ]
    with pytest.raises(DAGValidationError, match="Duplicate task key"):
        validate_and_normalize_dag(tasks)


def test_rejects_unknown_dependency():
    tasks = [
        TaskInput(key="a", name="A", depends_on=["ghost"]),
    ]
    with pytest.raises(DAGValidationError, match="unknown task 'ghost'"):
        validate_and_normalize_dag(tasks)


def test_rejects_self_dependency():
    tasks = [
        TaskInput(key="a", name="A", depends_on=["a"]),
    ]
    with pytest.raises(DAGValidationError, match="cannot depend on itself"):
        validate_and_normalize_dag(tasks)


def test_rejects_two_node_cycle():
    tasks = [
        TaskInput(key="a", name="A", depends_on=["b"]),
        TaskInput(key="b", name="B", depends_on=["a"]),
    ]
    with pytest.raises(DAGValidationError, match="circular dependency"):
        validate_and_normalize_dag(tasks)


def test_rejects_three_node_cycle():
    tasks = [
        TaskInput(key="a", name="A", depends_on=["c"]),
        TaskInput(key="b", name="B", depends_on=["a"]),
        TaskInput(key="c", name="C", depends_on=["b"]),
    ]
    with pytest.raises(DAGValidationError, match="circular dependency"):
        validate_and_normalize_dag(tasks)
