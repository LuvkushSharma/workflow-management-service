from datetime import UTC, datetime

from workflow_management.models import Workflow, WorkflowVersion
from workflow_management import persistence
from workflow_management.config import settings
from workflow_management.persistence import MongoWorkflowRepository, _mongo_uri


def test_mongo_workflow_document_round_trip_preserves_versions() -> None:
    now = datetime.now(UTC)
    workflow = Workflow(
        id="workflow-1", tenant_id="tenant-1", name="Example", description="Test",
        created_at=now, updated_at=now,
        versions=[WorkflowVersion(
            id="version-1", workflow_id="workflow-1", tenant_id="tenant-1",
            version_number=1, status="active", definition={"nodes": []},
            editor_state={"zoom": 1.2}, created_at=now, activated_at=now,
        )],
    )

    document = MongoWorkflowRepository._to_document(workflow, 7)
    restored = MongoWorkflowRepository._from_document(document)

    assert restored.id == "workflow-1"
    assert restored.tenant_id == "tenant-1"
    assert restored._mongo_revision == 7
    assert restored.versions[0].version_number == 1
    assert restored.versions[0].status == "active"
    assert restored.versions[0].editor_state == {"zoom": 1.2}


def test_mongo_connection_escapes_credentials_and_uses_database(monkeypatch) -> None:
    monkeypatch.setenv("MONGO_DB_URI_TEMPLATE", "mongodb+srv://placeholder:placeholder@cluster.example.net/")
    monkeypatch.setenv("MONGO_DB_USER_NAME", "user@team")
    monkeypatch.setenv("MONGO_DB_USER_PASSWORD", "pass/word")
    monkeypatch.setenv("MONGO_DB_NAME", "workflows")

    uri, database = _mongo_uri()

    assert "user%40team:pass%2Fword@cluster.example.net/workflows" in uri
    assert database == "workflows"


def test_repository_factory_selects_configured_mongo_adapter(monkeypatch) -> None:
    selected = object()
    monkeypatch.setattr(settings, "workflow_storage_provider", "mongodb")
    monkeypatch.setattr(persistence, "mongo_workflow_repository", lambda: selected)

    assert persistence.get_workflow_repository(None) is selected
