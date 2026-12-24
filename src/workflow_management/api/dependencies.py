"""Internal service authentication and tenant context."""

import re
import secrets

from fastapi import Header, HTTPException, status

from workflow_management.config import settings

_TENANT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def require_tenant_id(
    authorization: str | None = Header(default=None),
    tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> str:
    """Require the platform backend's internal token and tenant context."""
    expected = settings.workflow_service_token.get_secret_value()
    if len(expected) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Internal service authentication needs a 32-character or longer token",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid service authorization is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    provided = authorization.removeprefix("Bearer ")
    if not secrets.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid service authorization is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if tenant_id is None or not _TENANT_ID.fullmatch(tenant_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid X-Tenant-ID header is required",
        )
    return tenant_id

