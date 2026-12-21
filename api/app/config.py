"""Settings read from the environment (docs/architecture.md section 12).

Secrets are `SecretStr` so they never show up in repr or logs. A missing required
secret stops startup with a validation error that names the variable, not its value.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCALHOST = {"127.0.0.1", "localhost", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Secrets: required, no defaults.
    database_url_student: SecretStr
    database_url_admin: SecretStr
    openrouter_api_key: SecretStr
    resume_code_pepper: SecretStr
    rate_limit_key: SecretStr
    admin_session_secret: SecretStr

    # Not secret.
    app_env: Literal["dev", "test", "prod"] = "prod"
    app_release: Literal["R1", "R2"] = "R1"
    public_origin: str = "https://localhost:3000"
    trusted_proxy: str = ""
    admin_allowed_cidrs: str = "127.0.0.1/32,::1/128"
    cookie_secure: bool = True
    web_bind_host: str = "127.0.0.1"
    ai_enabled: bool = True
    ai_global_hourly_call_limit: int = 2000
    ai_call_cap: int = 20
    ai_timeout_conversation_s: float = 8
    ai_timeout_report_s: float = 30
    openrouter_model_conversation: str = ""
    openrouter_model_report: str = ""
    openrouter_provider_allowlist: str = ""
    resume_global_alert_threshold: int = 200
    max_student_body_bytes: int = 16384
    max_text_chars: int = 500
    max_import_bytes: int = 2097152
    otel_traces_exporter: str = "none"

    @model_validator(mode="after")
    def _cookie_secure_rule(self) -> Settings:
        # C14: COOKIE_SECURE=false only when the web port is bound to localhost.
        if not self.cookie_secure and self.web_bind_host not in _LOCALHOST:
            raise ValueError("COOKIE_SECURE=false is only allowed when WEB_BIND_HOST is localhost")
        # C7/C8: bad network settings stop startup rather than silently opening admin routes.
        admin, proxy = self.admin_networks(), self.trusted_proxy_networks()
        if any(a.overlaps(p) for a in admin for p in proxy):
            raise ValueError("ADMIN_ALLOWED_CIDRS must not overlap TRUSTED_PROXY")
        return self

    def admin_networks(self) -> list[IPNetwork]:
        return _parse_networks(self.admin_allowed_cidrs, "ADMIN_ALLOWED_CIDRS")

    def trusted_proxy_networks(self) -> list[IPNetwork]:
        return _parse_networks(self.trusted_proxy, "TRUSTED_PROXY")


IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse_networks(value: str, name: str) -> list[IPNetwork]:
    out: list[IPNetwork] = []
    for part in (p.strip() for p in value.split(",")):
        if not part:
            continue
        try:
            out.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            raise ValueError(f"{name} must be a comma-separated list of IPs or CIDRs") from None
    return out


@lru_cache
def get_settings() -> Settings:
    return Settings()
