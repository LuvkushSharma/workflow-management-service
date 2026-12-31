"""Persistence ports and adapters for versioned workflow aggregates."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Protocol
from urllib.parse import quote, urlsplit
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from workflow_management.config import settings
from workflow_management.models import Workflow, WorkflowVersion, utc_now


class WorkflowRepository(Protocol):
    def check_connection(self) -> None: ...
    def get(self, workflow_id: str, tenant_id: str, *, lock: bool = False) -> Workflow | None: ...
    def list(self, tenant_id: str, *, limit: int, offset: int) -> list[Workflow]: ...
    def insert(self, workflow: Workflow) -> Workflow: ...
    def save(self, workflow: Workflow) -> bool: ...
    def delete(self, workflow_id: str, tenant_id: str) -> bool: ...


class SQLAlchemyWorkflowRepository:
    """SQL adapter retained for local development and existing SQL deployments."""

    def __init__(self, session: Session):
        self.session = session

    def check_connection(self) -> None:
        self.session.connection().exec_driver_sql("SELECT 1")

    def get(self, workflow_id: str, tenant_id: str, *, lock: bool = False) -> Workflow | None:
        query = select(Workflow).options(selectinload(Workflow.versions)).where(
            Workflow.id == workflow_id, Workflow.tenant_id == tenant_id
        )
        if lock:
            query = query.with_for_update()
        return self.session.scalar(query)

    def list(self, tenant_id: str, *, limit: int, offset: int) -> list[Workflow]:
        query = (select(Workflow).options(selectinload(Workflow.versions))
                 .where(Workflow.tenant_id == tenant_id)
                 .order_by(Workflow.updated_at.desc(), Workflow.id)
                 .limit(limit).offset(offset))
        return list(self.session.scalars(query).all())

    def insert(self, workflow: Workflow) -> Workflow:
        self.session.add(workflow)
        self.session.commit()
        self.session.refresh(workflow)
        return workflow

    def save(self, workflow: Workflow) -> bool:
        self.session.merge(workflow)
        self.session.commit()
        return True

    def delete(self, workflow_id: str, tenant_id: str) -> bool:
        workflow = self.get(workflow_id, tenant_id, lock=True)
        if workflow is None:
            return False
        self.session.delete(workflow)
        self.session.commit()
        return True


def _mongo_uri() -> tuple[str, str]:
    template = os.getenv("MONGO_DB_URI_TEMPLATE", "").strip()
    username = os.getenv("MONGO_DB_USER_NAME", "").strip()
    password = os.getenv("MONGO_DB_USER_PASSWORD", "")
    database = os.getenv("MONGO_DB_NAME", "workflow_management").strip() or "workflow_management"
    parsed = urlsplit(template)
    if not template or not username or not password:
        raise RuntimeError("MongoDB requires MONGO_DB_URI_TEMPLATE, MONGO_DB_USER_NAME, and MONGO_DB_USER_PASSWORD")
    if parsed.scheme not in {"mongodb", "mongodb+srv"} or not parsed.hostname:
        raise RuntimeError("MONGO_DB_URI_TEMPLATE must be a MongoDB Atlas connection URI")
    host = parsed.netloc.rsplit("@", 1)[-1]
    options = parsed.query or "retryWrites=true&w=majority&appName=WorkflowManagement"
    return f"{parsed.scheme}://{quote(username, safe='')}:{quote(password, safe='')}@{host}/{quote(database, safe='')}?{options}", database


class MongoWorkflowRepository:
    """Mongo Atlas adapter storing each workflow and its versions atomically."""

    def __init__(self, uri: str, database_name: str):
        from pymongo import MongoClient
        from pymongo.server_api import ServerApi
        self.client = MongoClient(uri, server_api=ServerApi("1"), serverSelectionTimeoutMS=5000, appname="WorkflowManagement")
        self.collection = self.client[database_name]["workflows"]
        self.collection.create_index([("tenant_id", 1), ("updated_at", -1)])
        self.collection.create_index([("tenant_id", 1), ("name", 1)])

    def check_connection(self) -> None:
        self.client.admin.command("ping")

    def close(self) -> None:
        self.client.close()

    @staticmethod
    def _to_document(workflow: Workflow, revision: int) -> dict:
        return {
            "_id": workflow.id,
            "tenant_id": workflow.tenant_id,
            "name": workflow.name,
            "description": workflow.description,
            "created_at": workflow.created_at or utc_now(),
            "updated_at": workflow.updated_at or utc_now(),
            "revision": revision,
            "versions": [{
                "id": version.id or str(uuid4()),
                "workflow_id": workflow.id,
                "tenant_id": version.tenant_id,
                "version_number": version.version_number,
                "status": version.status,
                "definition": version.definition,
                "editor_state": version.editor_state or {},
                "created_at": version.created_at or utc_now(),
                "activated_at": version.activated_at,
            } for version in sorted(workflow.versions, key=lambda item: item.version_number)],
        }

    @staticmethod
    def _from_document(document: dict) -> Workflow:
        versions = [WorkflowVersion(
            id=item["id"], workflow_id=document["_id"], tenant_id=item["tenant_id"],
            version_number=item["version_number"], status=item["status"],
            definition=item["definition"], editor_state=item.get("editor_state") or {},
            created_at=item.get("created_at"), activated_at=item.get("activated_at"),
        ) for item in document.get("versions", [])]
        workflow = Workflow(
            id=document["_id"], tenant_id=document["tenant_id"], name=document["name"],
            description=document.get("description"), created_at=document.get("created_at"),
            updated_at=document.get("updated_at"), versions=versions,
        )
        workflow._mongo_revision = document.get("revision", 1)
        return workflow

    def get(self, workflow_id: str, tenant_id: str, *, lock: bool = False) -> Workflow | None:
        doc = self.collection.find_one({"_id": workflow_id, "tenant_id": tenant_id})
        return self._from_document(doc) if doc else None

    def list(self, tenant_id: str, *, limit: int, offset: int) -> list[Workflow]:
        docs = self.collection.find({"tenant_id": tenant_id}).sort([("updated_at", -1), ("_id", 1)]).skip(offset).limit(limit)
        return [self._from_document(doc) for doc in docs]

    def insert(self, workflow: Workflow) -> Workflow:
        doc = self._to_document(workflow, 1)
        self.collection.insert_one(doc)
        return self._from_document(doc)

    def save(self, workflow: Workflow) -> bool:
        revision = getattr(workflow, "_mongo_revision", 1)
        doc = self._to_document(workflow, revision + 1)
        result = self.collection.replace_one({"_id": workflow.id, "tenant_id": workflow.tenant_id, "revision": revision}, doc)
        if result.modified_count == 1:
            workflow._mongo_revision = revision + 1
            return True
        return False

    def delete(self, workflow_id: str, tenant_id: str) -> bool:
        result = self.collection.delete_one({"_id": workflow_id, "tenant_id": tenant_id})
        return result.deleted_count == 1


@lru_cache(maxsize=1)
def mongo_workflow_repository() -> MongoWorkflowRepository:
    uri, database = _mongo_uri()
    return MongoWorkflowRepository(uri, database)


def get_workflow_repository(session: Session) -> WorkflowRepository:
    provider = settings.workflow_storage_provider.strip().casefold()
    if provider in {"sqlalchemy", "sqlite", "postgresql"}:
        return SQLAlchemyWorkflowRepository(session)
    if provider == "mongodb":
        return mongo_workflow_repository()
    raise RuntimeError("WORKFLOW_STORAGE_PROVIDER must be 'sqlalchemy' or 'mongodb'")
