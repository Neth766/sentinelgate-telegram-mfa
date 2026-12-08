"""Application configuration.

All configuration comes from environment variables prefixed with ``SG_`` (or a
``.env`` file in the backend directory). Secrets are wrapped in ``SecretStr`` so
they are never rendered by ``repr()`` or accidental logging.
"""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

TelegramMode = Literal["webhook", "polling", "dev_outbox", "disabled"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="SG_", extra="ignore", env_file_encoding="utf-8"
    )

    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "SentinelGate"
    database_url: str = "sqlite:///./sentinelgate.db"

    # Root secret. Every purpose-specific key (CSRF, OTP MAC, token hashing,
    # recovery-code MAC) is derived from it with HMAC-based key separation.
    secret_key: SecretStr = Field(default=SecretStr(""))

    public_url: str = "http://localhost:5173"
    allowed_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    cookie_secure: bool = False
    trust_proxy_headers: bool = False
    serve_frontend_dist: str | None = None

    # Telegram
    telegram_mode: TelegramMode = "dev_outbox"
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str | None = None
    telegram_webhook_secret: SecretStr | None = None
    telegram_api_base: str = "https://api.telegram.org"
    telegram_timeout_seconds: float = 8.0
    telegram_max_send_attempts: int = 3
    telegram_per_chat_interval_seconds: float = 1.0
    telegram_global_rate_per_second: float = 25.0
    webhook_max_body_bytes: int = 65_536

    # Sessions
    session_idle_minutes: int = 30
    session_absolute_hours: int = 12
    reauth_window_minutes: int = 10
    enrollment_session_minutes: int = 30

    # Authentication policy defaults (admins can tighten/loosen within bounds at runtime)
    require_mfa: bool = True
    login_transaction_ttl_seconds: int = 600
    otp_ttl_seconds: int = 300
    otp_digits: int = 6
    otp_max_attempts: int = 5
    resend_cooldown_seconds: int = 30
    max_resends_per_transaction: int = 3
    link_token_ttl_seconds: int = 600
    login_ip_limit_per_15min: int = 50
    login_failures_before_delay: int = 5
    register_ip_limit_per_hour: int = 10
    account_otp_failures_per_hour: int = 20

    # Password hashing (Argon2id). Defaults follow OWASP's 2024 guidance (m=19MiB,t=2,p=1
    # minimum); we use stronger defaults. Tests lower these for speed.
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65_536
    argon2_parallelism: int = 2

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        secret = self.secret_key.get_secret_value()
        if len(secret) < 32:
            raise ValueError(
                "SG_SECRET_KEY must be set to at least 32 characters. "
                "Run `python -m app.cli init-env` to generate a local .env file."
            )
        if self.environment == "production":
            problems = []
            if not self.cookie_secure:
                problems.append("SG_COOKIE_SECURE must be true")
            if self.telegram_mode not in ("webhook", "polling"):
                problems.append("SG_TELEGRAM_MODE must be webhook or polling")
            if not self.telegram_bot_token:
                problems.append("SG_TELEGRAM_BOT_TOKEN is required")
            if not self.telegram_bot_username:
                problems.append("SG_TELEGRAM_BOT_USERNAME is required")
            if self.telegram_mode == "webhook" and not self.telegram_webhook_secret:
                problems.append("SG_TELEGRAM_WEBHOOK_SECRET is required in webhook mode")
            if not self.public_url.startswith("https://"):
                problems.append("SG_PUBLIC_URL must use https")
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        if self.telegram_mode in ("webhook", "polling") and not self.telegram_bot_token:
            raise ValueError("SG_TELEGRAM_BOT_TOKEN is required for webhook/polling mode")
        if self.telegram_webhook_secret is not None:
            import re

            if not re.fullmatch(r"[A-Za-z0-9_-]{16,256}", self.telegram_webhook_secret.get_secret_value()):
                raise ValueError(
                    "SG_TELEGRAM_WEBHOOK_SECRET must be 16-256 chars of A-Z a-z 0-9 _ -"
                )
        if not (6 <= self.otp_digits <= 8):
            raise ValueError("SG_OTP_DIGITS must be between 6 and 8")
        return self

    def derive_key(self, purpose: str) -> bytes:
        """Derive an independent sub-key for one purpose (key separation)."""
        return hmac.new(
            self.secret_key.get_secret_value().encode(),
            b"sentinelgate/v1/" + purpose.encode(),
            hashlib.sha256,
        ).digest()

    @property
    def is_dev_outbox(self) -> bool:
        return self.telegram_mode == "dev_outbox" and self.environment != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
