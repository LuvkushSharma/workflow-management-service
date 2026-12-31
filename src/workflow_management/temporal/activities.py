"""Registered activity implementations used by Temporal workers."""

import asyncio
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from temporalio.exceptions import ApplicationError
from temporalio import activity
from workflow_management.config import settings


@activity.defn(name="greet")
async def greet(name: str) -> str:
    """Return a greeting; this activity is the first worker exercise."""
    return f"Hello, {name}!"


@activity.defn(name="run_agent")
async def run_agent(payload: dict) -> dict:
    """Call one active platform agent from a Temporal activity."""
    token = settings.workflow_service_token.get_secret_value()
    if not token:
        raise ApplicationError("Workflow service token is not configured", non_retryable=True)
    url = f"{settings.agent_platform_base_url.rstrip('/')}/api/v1/agents/internal/{payload['agent_id']}/runs"
    try:
        async with httpx.AsyncClient(timeout=360) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": payload["tenant_id"]},
                json={
                    "message": payload["message"],
                    "user_id": payload.get("user_id"),
                    "session_id": payload.get("session_id"),
                },
            )
            if response.status_code >= 400:
                    raise ApplicationError(f"Agent action failed (HTTP {response.status_code})", non_retryable=response.status_code < 500)
            return response.json()
    except httpx.HTTPError as exc:
        raise ApplicationError("Agent platform request failed", non_retryable=False) from exc


@activity.defn(name="run_llm")
async def run_llm(payload: dict) -> dict:
    """Call the platform's configured workspace model from a workflow step."""
    token = settings.workflow_service_token.get_secret_value()
    if not token:
        raise ApplicationError("Workflow service token is not configured", non_retryable=True)
    url = f"{settings.agent_platform_base_url.rstrip('/')}/api/v1/agents/internal/llm"
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": payload["tenant_id"]},
                json={"system_prompt": payload["system_prompt"], "message": payload["message"]},
            )
            if response.status_code >= 400:
                raise ApplicationError(f"AI model step failed (HTTP {response.status_code})", non_retryable=response.status_code < 500)
            return response.json()
    except httpx.HTTPError as exc:
        raise ApplicationError("AI model request to the platform failed", non_retryable=False) from exc


@activity.defn(name="search_knowledge")
async def search_knowledge(payload: dict) -> list[dict]:
    """Search workspace-indexed documents through the platform API."""
    token = settings.workflow_service_token.get_secret_value()
    if not token:
        raise ApplicationError("Workflow service token is not configured", non_retryable=True)
    url = f"{settings.agent_platform_base_url.rstrip('/')}/api/v1/agents/internal/knowledge/search"
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": payload["tenant_id"]},
                json={"query": payload["query"], "limit": payload.get("limit", 5)},
            )
            if response.status_code >= 400:
                raise ApplicationError(f"Knowledge search failed (HTTP {response.status_code})", non_retryable=response.status_code < 500)
            return response.json()
    except httpx.HTTPError as exc:
        raise ApplicationError("Knowledge search request to the platform failed", non_retryable=False) from exc


async def _guard_endpoint(url: str) -> None:
    parsed = urlsplit(url)
    local_http = settings.app_env == "local" and parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if not parsed.hostname or (parsed.scheme != "https" and not local_http) or parsed.username or parsed.password or parsed.fragment:
        raise ApplicationError("HTTP action needs a valid HTTPS endpoint (localhost HTTP is allowed in local development)", non_retryable=True)
    if parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
        return
    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ApplicationError("HTTP action host could not be resolved", non_retryable=True) from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ApplicationError("HTTP action endpoint resolves to a non-public address", non_retryable=True)


@activity.defn(name="http_request")
async def http_request(payload: dict) -> object:
    """Call a configured HTTP endpoint with the current graph data as JSON."""
    config = payload["config"]
    url = str(config["url"])
    await _guard_endpoint(url)
    method = str(config.get("method", "POST")).upper()
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        raise ApplicationError("HTTP action method is unsupported", non_retryable=True)
    headers = {"Accept": "application/json"}
    env_ref = str(config.get("auth_env_var", "")).strip()
    if env_ref:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,99}", env_ref):
            raise ApplicationError("HTTP auth environment variable reference is invalid", non_retryable=True)
        approved = {name.strip() for name in settings.workflow_http_secret_env_allowlist.split(",") if name.strip()}
        if env_ref not in approved:
            raise ApplicationError(
                f"{env_ref} is not approved for workflow HTTP actions; add it to WORKFLOW_HTTP_SECRET_ENV_ALLOWLIST",
                non_retryable=True,
            )
        if not os.environ.get(env_ref):
            raise ApplicationError(f"Set {env_ref} in the workflow service environment", non_retryable=True)
        header_name = str(config.get("auth_header", "Authorization"))
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,99}", header_name):
            raise ApplicationError("HTTP auth header name is invalid", non_retryable=True)
        prefix = str(config.get("auth_prefix", "Bearer "))
        allowed_prefixes = {"", "Bearer ", "Token ", "ApiKey ", "Basic "}
        if prefix not in allowed_prefixes:
            raise ApplicationError("HTTP auth prefix must be a standard prefix; keep the secret in the worker environment", non_retryable=True)
        headers[header_name] = prefix + os.environ[env_ref]
    body = payload.get("input", {})
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.request(method, url, params=body if method == "GET" else None, json=None if method == "GET" else body, headers=headers)
            response.raise_for_status()
            if "json" in response.headers.get("content-type", ""):
                result = response.json()
                rendered = json.dumps(result, default=str)
                return result if len(rendered) <= 30_000 else {"truncated": True, "result": rendered[:30_000]}
            return response.text[:30_000]
    except httpx.HTTPStatusError as exc:
        raise ApplicationError(f"HTTP action endpoint returned HTTP {exc.response.status_code}", non_retryable=exc.response.status_code < 500) from exc
    except httpx.HTTPError as exc:
        raise ApplicationError("HTTP action request failed", non_retryable=False) from exc


@activity.defn(name="run_custom_code")
async def run_custom_code(payload: dict) -> object:
    """Run developer-authored local code in a time-bounded child process."""
    language = payload.get("language")
    if language not in {"python", "node"}:
        raise ApplicationError("Choose Python or Node.js for the custom code step", non_retryable=True)
    code = str(payload.get("code", ""))
    if not code or len(code) > 50_000:
        raise ApplicationError("Custom code must contain between 1 and 50,000 characters", non_retryable=True)
    if language == "python":
        source = code + "\nimport json as _ns_json, sys as _ns_sys\n_ns_result = handler(_ns_json.loads(_ns_sys.stdin.read()))\nprint(_ns_json.dumps(_ns_result, default=str))\n"
        command = [sys.executable, "-I"]
        suffix = ".py"
    else:
        node = shutil.which("node")
        if not node:
            raise ApplicationError("Node.js is not installed in the workflow worker environment", non_retryable=True)
        source = code + "\nconst _ns_input = JSON.parse(require('fs').readFileSync(0, 'utf8'));\nPromise.resolve(handler(_ns_input)).then(value => process.stdout.write(JSON.stringify(value))).catch(error => { console.error(error.message); process.exit(1); });\n"
        command = [node]
        suffix = ".cjs"
    try:
        with tempfile.TemporaryDirectory(prefix="northstar-workflow-") as directory:
            script = Path(directory) / ("handler" + suffix)
            script.write_text(source, encoding="utf-8")
            process = await asyncio.create_subprocess_exec(
                *command, str(script), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=directory, env={"PATH": os.environ.get("PATH", ""), "HOME": directory},
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(json.dumps(payload.get("input", {})).encode()), timeout=12)
            except TimeoutError as exc:
                process.kill(); await process.wait()
                raise ApplicationError("Custom code exceeded the 12 second time limit", non_retryable=True) from exc
        if process.returncode != 0:
            raise ApplicationError("Custom code failed: " + stderr.decode(errors="replace")[-1000:], non_retryable=True)
        if len(stdout) > 30_000:
            raise ApplicationError("Custom code output exceeded 30 KB", non_retryable=True)
        lines = stdout.decode(errors="replace").strip().splitlines()
        return json.loads(lines[-1]) if lines else None
    except (OSError, json.JSONDecodeError) as exc:
        raise ApplicationError("Custom code must return a JSON-serializable result", non_retryable=True) from exc

