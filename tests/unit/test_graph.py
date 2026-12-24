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


def test_executable_graph_requires_custom_code_runtime_configuration():
    graph = {
        "nodes": [
            {"id": "start", "type": "manual_trigger"},
            {"id": "code", "type": "custom_code"},
            {"id": "done", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "code"}, {"source": "code", "target": "done"}],
    }
    with pytest.raises(ValueError, match="Python or Node.js"):
        validate_executable(graph)
    graph["nodes"][1]["config"] = {"language": "python", "code": "def handler(inputs): return inputs"}
    validate_executable(graph)


@pytest.mark.parametrize(
    ("kind", "config"),
    [
        ("http", {"url": "https://example.com"}),
        ("llm", {"system_prompt": "Summarize {{input}}"}),
    ],
)
def test_executable_graph_accepts_configured_http_and_model_steps(kind, config):
    graph = {
        "nodes": [
            {"id": "start", "type": "manual_trigger"},
            {"id": "action", "type": kind, "config": config},
            {"id": "done", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "action"}, {"source": "action", "target": "done"}],
    }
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


def test_agent_step_requires_selected_agent_profile():
    graph = {
        "nodes": [
            {"id": "start", "type": "manual_trigger"},
            {"id": "agent", "type": "agent", "config": {}},
            {"id": "done", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "agent"}, {"source": "agent", "target": "done"}],
    }
    with pytest.raises(ValueError, match="select an active agent"):
        validate_executable(graph)
    graph["nodes"][1]["config"]["agent_id"] = "agent-123"
    validate_executable(graph)
