"""Validated request and response schemas for workflow definitions."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WorkflowStatus = Literal["draft", "active", "shadow", "archived"]


class WorkflowNode(BaseModel):
    """A graph node with a stable ID, action type, and JSON configuration."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    type: str = Field(min_length=1, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)


class WorkflowEdge(BaseModel):
    """A directed connection between two graph nodes."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=128)
    target: str = Field(min_length=1, max_length=128)
    source_handle: str | None = Field(default=None, max_length=128)
    target_handle: str | None = Field(default=None, max_length=128)


class WorkflowDefinition(BaseModel):
    """Execution graph independent of editor canvas coordinates."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    nodes: list[WorkflowNode] = Field(min_length=1, max_length=200)
    edges: list[WorkflowEdge] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_graph_references(self) -> "WorkflowDefinition":
        node_ids = [node.id for node in self.nodes]
        if len(set(node_ids)) != len(node_ids):
            raise ValueError("Workflow node IDs must be unique")
        edge_ids = [edge.id for edge in self.edges]
        if len(set(edge_ids)) != len(edge_ids):
            raise ValueError("Workflow edge IDs must be unique")
        known_ids = set(node_ids)
        for edge in self.edges:
            if edge.source not in known_ids or edge.target not in known_ids:
                raise ValueError("Every edge source and target must refer to a workflow node")
        return self


class WorkflowCreate(BaseModel):
    """Create a workflow and its first draft version."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    definition: WorkflowDefinition
    editor_state: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def strip_workflow_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Workflow name cannot be blank")
        return normalized


class WorkflowVersionCreate(BaseModel):
    """Create the next editable version, optionally replacing its graph."""

    model_config = ConfigDict(extra="forbid")

    definition: WorkflowDefinition | None = None
    editor_state: dict[str, Any] | None = None


class WorkflowVersionUpdate(BaseModel):
    """Replace the graph or visual editor state of a draft version."""

    model_config = ConfigDict(extra="forbid")

    definition: WorkflowDefinition
    editor_state: dict[str, Any] = Field(default_factory=dict)


class WorkflowTransition(BaseModel):
    """Request an explicit lifecycle transition."""

    model_config = ConfigDict(extra="forbid")

    target_status: Literal["active", "shadow", "archived"]


class WorkflowVersionResponse(BaseModel):
    """Workflow version returned by the API."""

    id: str
    version_number: int
    status: WorkflowStatus
    definition: WorkflowDefinition
    editor_state: dict[str, Any]
    created_at: datetime
    activated_at: datetime | None


class WorkflowResponse(BaseModel):
    """Workflow metadata and its versions."""

    id: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    versions: list[WorkflowVersionResponse]

