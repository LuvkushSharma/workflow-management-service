import asyncio

from pydantic import SecretStr

from workflow_management.config import settings
from workflow_management.temporal import client as temporal_client


def test_temporal_cloud_connection_uses_api_key_and_tls(monkeypatch) -> None:
    calls = []

    async def connect(target_host, **kwargs):
        calls.append((target_host, kwargs))
        return object()

    monkeypatch.setattr(temporal_client.Client, "connect", connect)
    monkeypatch.setattr(settings, "temporal_address", "northstar.example.tmprl.cloud:7233")
    monkeypatch.setattr(settings, "temporal_namespace", "northstar.example")
    monkeypatch.setattr(settings, "temporal_api_key", SecretStr("temporal-test-key"))

    asyncio.run(temporal_client.connect_temporal())

    assert calls == [(
        "northstar.example.tmprl.cloud:7233",
        {"namespace": "northstar.example", "api_key": "temporal-test-key", "tls": True},
    )]


def test_local_temporal_connection_keeps_authentication_disabled(monkeypatch) -> None:
    calls = []

    async def connect(target_host, **kwargs):
        calls.append((target_host, kwargs))
        return object()

    monkeypatch.setattr(temporal_client.Client, "connect", connect)
    monkeypatch.setattr(settings, "temporal_address", "localhost:7233")
    monkeypatch.setattr(settings, "temporal_namespace", "default")
    monkeypatch.setattr(settings, "temporal_api_key", SecretStr(""))

    asyncio.run(temporal_client.connect_temporal())

    assert calls == [(
        "localhost:7233",
        {"namespace": "default", "api_key": None, "tls": None},
    )]
