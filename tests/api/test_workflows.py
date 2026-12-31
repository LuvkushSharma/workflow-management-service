"""Workflow version API behavior and tenant isolation."""

from fastapi.testclient import TestClient


def graph(label: str = "start") -> dict[str, object]:
    return {
        "schema_version": 1,
        "nodes": [{"id": label, "type": "trigger.manual", "config": {}}],
        "edges": [],
    }


def create_payload(name: str = "Demo workflow") -> dict[str, object]:
    return {
        "name": name,
        "description": "A draft used by the API test.",
        "definition": graph(),
        "editor_state": {"viewport": {"x": 0, "y": 0, "zoom": 1}},
    }


def test_create_and_list_workflows_are_scoped_to_tenant(
    client: TestClient, service_headers: dict[str, str]
) -> None:
    created = client.post("/internal/v1/workflows", json=create_payload(), headers=service_headers)

    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "Demo workflow"
    assert body["versions"][0]["version_number"] == 1
    assert body["versions"][0]["status"] == "draft"

    other_tenant = {**service_headers, "X-Tenant-ID": "tenant-other"}
    assert client.get("/internal/v1/workflows", headers=other_tenant).json() == []
    assert (
        client.get(f"/internal/v1/workflows/{body['id']}", headers=other_tenant).status_code
        == 404
    )


def test_draft_can_be_updated_and_versioned_then_published(
    client: TestClient, service_headers: dict[str, str]
) -> None:
    created = client.post("/internal/v1/workflows", json=create_payload(), headers=service_headers)
    workflow_id = created.json()["id"]

    updated = client.put(
        f"/internal/v1/workflows/{workflow_id}/versions/1",
        json={"definition": graph("updated-start"), "editor_state": {"zoom": 1.2}},
        headers=service_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["definition"]["nodes"][0]["id"] == "updated-start"

    active = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions/1/transitions",
        json={"target_status": "active"},
        headers=service_headers,
    )
    assert active.status_code == 200
    assert active.json()["status"] == "active"

    rejected_update = client.put(
        f"/internal/v1/workflows/{workflow_id}/versions/1",
        json={"definition": graph("illegal-change")},
        headers=service_headers,
    )
    assert rejected_update.status_code == 409

    next_version = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions",
        json={},
        headers=service_headers,
    )
    assert next_version.status_code == 201
    assert next_version.json()["version_number"] == 2
    assert next_version.json()["status"] == "draft"


def test_new_active_version_archives_old_active_and_shadow_is_separate(
    client: TestClient, service_headers: dict[str, str]
) -> None:
    created = client.post("/internal/v1/workflows", json=create_payload(), headers=service_headers)
    workflow_id = created.json()["id"]
    transition_url = f"/internal/v1/workflows/{workflow_id}/versions/1/transitions"

    assert (
        client.post(
            transition_url,
            json={"target_status": "active"},
            headers=service_headers,
        ).status_code
        == 200
    )
    version_two = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions",
        json={"definition": graph("shadow-start")},
        headers=service_headers,
    ).json()
    shadow = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions/2/transitions",
        json={"target_status": "shadow"},
        headers=service_headers,
    )
    assert shadow.status_code == 200
    assert shadow.json()["status"] == "shadow"

    version_three = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions",
        json={"definition": graph("new-active-start")},
        headers=service_headers,
    ).json()
    active = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions/{version_three['version_number']}/transitions",
        json={"target_status": "active"},
        headers=service_headers,
    )
    assert active.status_code == 200

    versions = client.get(
        f"/internal/v1/workflows/{workflow_id}", headers=service_headers
    ).json()["versions"]
    statuses = {item["version_number"]: item["status"] for item in versions}
    assert statuses == {1: "archived", 2: "shadow", 3: "active"}
    assert version_two["status"] == "draft"


def test_invalid_graph_references_and_missing_service_auth_are_rejected(
    client: TestClient, service_headers: dict[str, str]
) -> None:
    invalid = create_payload()
    invalid["definition"] = {
        "schema_version": 1,
        "nodes": [{"id": "start", "type": "trigger.manual", "config": {}}],
        "edges": [{"id": "bad", "source": "missing", "target": "start"}],
    }
    response = client.post("/internal/v1/workflows", json=invalid, headers=service_headers)
    assert response.status_code == 422

    missing_auth = client.post("/internal/v1/workflows", json=create_payload())
    assert missing_auth.status_code == 401


def test_workflow_version_transition_rejects_illegal_state_change(
    client: TestClient, service_headers: dict[str, str]
) -> None:
    created = client.post("/internal/v1/workflows", json=create_payload(), headers=service_headers)
    workflow_id = created.json()["id"]
    response = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions/1/transitions",
        json={"target_status": "active"},
        headers=service_headers,
    )
    assert response.status_code == 200

    illegal = client.post(
        f"/internal/v1/workflows/{workflow_id}/versions/1/transitions",
        json={"target_status": "shadow"},
        headers=service_headers,
    )
    assert illegal.status_code == 409


def test_workflow_can_be_deleted_with_its_schedule_and_versions(
    client: TestClient, service_headers: dict[str, str], monkeypatch
) -> None:
    from workflow_management.api.routes import execution

    deleted_schedules: list[str] = []

    class ScheduleHandle:
        async def delete(self) -> None:
            deleted_schedules.append("deleted")

    class TemporalClient:
        def get_schedule_handle(self, schedule_id: str) -> ScheduleHandle:
            assert schedule_id.startswith("platform:tenant-test:")
            return ScheduleHandle()

    async def temporal_client() -> TemporalClient:
        return TemporalClient()

    monkeypatch.setattr(execution, "client", temporal_client)
    created = client.post("/internal/v1/workflows", json=create_payload(), headers=service_headers)
    workflow_id = created.json()["id"]

    response = client.delete(f"/internal/v1/workflows/{workflow_id}", headers=service_headers)

    assert response.status_code == 204
    assert deleted_schedules == ["deleted"]
    assert client.get(f"/internal/v1/workflows/{workflow_id}", headers=service_headers).status_code == 404

