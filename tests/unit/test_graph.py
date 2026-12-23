"""Tests for graph branching and executable graph safety checks."""

import pytest

from workflow_management.temporal.graph import evaluate, validate_executable


def test_condition_supports_and_or_and_nested_groups():
    data = {"shipment": {"status": "late", "hours_late": 3}}
    group = {
        "operator": "AND",
        "rules": [
            {"field": "shipment.status", "operator": "equals", "value": "late"},
            {
                "operator": "OR",
                "rules": [
                    {"field": "shipment.hours_late", "operator": "greater_than", "value": 2},
                    {"field": "shipment.status", "operator": "equals", "value": "unknown"},
                ],
            },
        ],
    }
    assert evaluate(group, data) is True


def test_condition_contains_and_exists():
    assert evaluate(
        {
            "operator": "AND",
            "rules": [
                {"field": "labels", "operator": "contains", "value": "urgent"},
                {"field": "owner", "operator": "exists"},
            ],
        },
        {"labels": ["urgent"], "owner": "ops"},
    )


def test_executable_graph_requires_both_condition_branches():
    graph = {
        "nodes": [
            {"id": "start", "type": "manual_trigger"},
            {"id": "check", "type": "condition"},
            {"id": "done", "type": "end"},
        ],
        "edges": [
            {"source": "start", "target": "check"},
            {"source": "check", "target": "done", "source_handle": "true"},
        ],
    }
    with pytest.raises(ValueError, match="true and false"):
        validate_executable(graph)


def test_executable_graph_rejects_custom_code_until_isolated_runtime_exists():
    graph = {
        "nodes": [
            {"id": "start", "type": "manual_trigger"},
            {"id": "code", "type": "custom_code"},
            {"id": "done", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "code"}, {"source": "code", "target": "done"}],
    }
    with pytest.raises(ValueError, match="isolated runtime"):
        validate_executable(graph)


def test_executable_graph_requires_child_definition():
    graph = {
        "nodes": [
            {"id": "start", "type": "manual_trigger"},
            {"id": "child", "type": "child_workflow", "config": {"workflow_id": "child-id"}},
            {"id": "done", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "child"}, {"source": "child", "target": "done"}],
    }
    with pytest.raises(ValueError, match="target an active workflow"):
        validate_executable(graph)

    child = {"definition": {"nodes": [], "edges": []}, "version": 1, "child_definitions": {}}
    validate_executable(graph, {"child-id": child})
