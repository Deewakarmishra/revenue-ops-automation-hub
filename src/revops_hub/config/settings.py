"""Typed application settings sourced from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly typed runtime configuration.

    Every field has a safe default that lets the platform boot in mock
    mode without any real third-party credentials, so the demo works
    out of the box.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_env: Literal["development", "staging", "production"] = "development"
    app_name: str = "revops_hub"
    app_host: str = Field(default="127.0.0.1")
    app_port: int = 8000
    app_base_url: str = "http://localhost:8000"
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"

    # --- Security ---
    fernet_key: str = "__PLACEHOLDER__"
    session_secret: str = "__PLACEHOLDER__"

    # --- Database ---
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "revops_hub"
    postgres_user: str = "revops"
    postgres_password: str = "__PLACEHOLDER__"
    postgres_pool_size: int = 10
    postgres_pool_max_overflow: int = 20

    # --- Redis / RQ ---
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: str = ""
    redis_db: int = 0
    rq_queue_default: str = "revops:default"
    rq_queue_dlq: str = "revops:dlq"

    # --- Workflow engine ---
    workflow_dir: str = "./workflows"
    workflow_max_retries: int = 5
    workflow_retry_backoff_base: float = 2.0
    workflow_step_timeout_seconds: int = 30

    # --- Connector mode ---
    connector_mode: Literal["mock", "live"] = "mock"

    # --- Stripe ---
    stripe_webhook_secret: str = "__PLACEHOLDER__"
    stripe_api_key: str = "__PLACEHOLDER__"
    stripe_signature_tolerance_seconds: int = 300

    # --- Slack ---
    slack_webhook_url: str = "__PLACEHOLDER__"
    slack_default_channel: str = "#revenue"

    # --- HubSpot ---
    hubspot_private_app_token: str = "__PLACEHOLDER__"
    hubspot_base_url: str = "https://api.hubapi.com"

    # --- Email ---
    email_provider: Literal["mock", "sendgrid", "resend"] = "mock"
    email_api_key: str = "__PLACEHOLDER__"
    email_from_address: str = "ops@example.com"
    email_from_name: str = "RevenueOps Hub"

    # --- Demo seed ---
    demo_tenant_slug: str = "acme"
    demo_admin_email: str = "admin@acme.test"
    demo_admin_password: str = "demo-admin-password"

    # ---- derived helpers ----

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_url(self) -> str:
        auth = f":{self.redis_password}@" if self.redis_password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.redis_db}"

    @property
    def is_mock(self) -> bool:
        return self.connector_mode == "mock"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance.

    Tests can clear the cache with ``get_settings.cache_clear()``.
    """

    return Settings()
