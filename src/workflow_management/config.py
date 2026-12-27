"""Environment-backed configuration for local service processes."""

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr


class Settings(BaseSettings):
    """Settings shared by the API and Temporal worker entry points."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    app_name: str = "Workflow Management Service"
    log_level: str = "INFO"
    database_url: str = "sqlite:///./.local/workflow_management.db"
    workflow_storage_provider: str = "sqlalchemy"
    workflow_service_token: SecretStr = SecretStr("")
    agent_platform_base_url: str = "http://127.0.0.1:8001"
    workflow_http_secret_env_allowlist: str = ""
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "workflow-management"
    temporal_api_key: SecretStr = SecretStr("")


settings = Settings()

