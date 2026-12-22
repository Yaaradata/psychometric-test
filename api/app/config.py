"""Settings read from the environment (docs/architecture.md section 12).

Secrets are `SecretStr` so they never show up in repr or logs. A missing required
secret stops startup with a validation error that names the variable, not its value.
"""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCALHOST = {"127.0.0.1", "localhost", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Secrets: required, no defaults.
    database_url_student: SecretStr
    database_url_admin: SecretStr
    resume_code_pepper: SecretStr
    rate_limit_key: SecretStr
    admin_session_secret: SecretStr
    # AI keys: only the chosen provider's key is needed. None = variable missing (an empty value
    # is allowed and means "AI calls fail, the app falls back", as before).
    openrouter_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    # Not secret.
    app_env: Literal["dev", "test", "prod"] = "prod"
    app_release: Literal["R1", "R2"] = "R1"
    public_origin: str = "https://localhost:3000"
    trusted_proxy: str = ""
    admin_allowed_cidrs: str = "127.0.0.1/32,::1/128"
    cookie_secure: bool = True
    web_bind_host: str = "127.0.0.1"
    ai_enabled: bool = True
    # The KB loader does not load the report sheet yet: a local stack opts in to the sheet shipped
    # with the api. Off by default: an empty `report_template` table stays an error elsewhere.
    report_template_fallback: bool = False
    # "fake" installs the scripted persona gateway (dev/test only, for browser acceptance).
    ai_gateway: Literal["real", "fake"] = "real"
    # Per-IP session creations per hour. Raising it is allowed only outside prod (e2e runs).
    session_create_ip_limit: int = Field(default=30, ge=1)
    ai_global_hourly_call_limit: int = 2000
    ai_call_cap: int = 20
    ai_timeout_conversation_s: float = 8
    ai_timeout_report_s: float = 30
    # Which transport the gateway uses (ADR-0014). Default keeps existing setups unchanged.
    ai_provider: Literal["openrouter", "anthropic"] = "openrouter"
    anthropic_model_conversation: str = ""
    anthropic_model_report: str = ""
    # Allowed serving providers for either transport; falls back to OPENROUTER_PROVIDER_ALLOWLIST.
    ai_provider_allowlist: str = ""
    openrouter_model_conversation: str = ""
    openrouter_model_report: str = ""
    openrouter_provider_allowlist: str = ""
    resume_global_alert_threshold: int = 200
    max_student_body_bytes: int = 16384
    max_text_chars: int = 500
    max_import_bytes: int = 2097152
    otel_traces_exporter: str = "none"
    # Nightly maintenance (purge + determinism replay), in-process, one leader (architecture §2).
    maintenance_enabled: bool = True
    maintenance_at: str = "02:30"
    maintenance_tz: str = "Asia/Kolkata"
    replay_batch: int = 200
    # Prompt files (ai-call-design §8). The image copies prompts/ here; dev/tests use ./prompts.
    prompts_dir: str = "/srv/prompts"

    @model_validator(mode="after")
    def _cookie_secure_rule(self) -> Settings:
        # C14: COOKIE_SECURE=false only when the web port is bound to localhost.
        if not self.cookie_secure and self.web_bind_host not in _LOCALHOST:
            raise ValueError("COOKIE_SECURE=false is only allowed when WEB_BIND_HOST is localhost")
        if self.ai_provider == "openrouter" and self.openrouter_api_key is None:
            raise ValueError("openrouter_api_key is required when AI_PROVIDER=openrouter")
        if self.ai_provider == "anthropic":
            if self.anthropic_api_key is None:
                raise ValueError("anthropic_api_key is required when AI_PROVIDER=anthropic")
            for m in (self.anthropic_model_conversation, self.anthropic_model_report):
                if m.strip().lower().endswith("-latest"):
                    raise ValueError("ANTHROPIC_MODEL_* must be exact versioned names, not aliases")
        if self.app_env == "prod" and self.ai_gateway != "real":
            raise ValueError("AI_GATEWAY=fake is not allowed when APP_ENV=prod")
        if self.app_env == "prod" and self.session_create_ip_limit != 30:
            raise ValueError("SESSION_CREATE_IP_LIMIT can only be changed when APP_ENV is not prod")
        # C7/C8: bad network settings stop startup rather than silently opening admin routes.
        admin, proxy = self.admin_networks(), self.trusted_proxy_networks()
        if any(a.overlaps(p) for a in admin for p in proxy):
            raise ValueError("ADMIN_ALLOWED_CIDRS must not overlap TRUSTED_PROXY")
        # A bad schedule stops startup instead of silently never purging (C12).
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", self.maintenance_at):
            raise ValueError("MAINTENANCE_AT must be HH:MM (24 hour)")
        try:
            ZoneInfo(self.maintenance_tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("MAINTENANCE_TZ is not a known time zone") from None
        if not 1 <= self.replay_batch <= 500:
            raise ValueError("REPLAY_BATCH must be 1..500")
        return self

    def provider_allowlist(self) -> tuple[str, ...]:
        raw = self.ai_provider_allowlist.strip() or self.openrouter_provider_allowlist
        return tuple(p.strip() for p in raw.split(",") if p.strip())

    def ai_api_key(self) -> str:
        key = self.anthropic_api_key if self.ai_provider == "anthropic" else self.openrouter_api_key
        return key.get_secret_value() if key else ""

    def admin_networks(self) -> list[IPNetwork]:
        return _parse_networks(self.admin_allowed_cidrs, "ADMIN_ALLOWED_CIDRS")

    def _proxy_parts(self) -> list[str]:
        return [p.strip() for p in self.trusted_proxy.split(",") if p.strip()]

    def trusted_proxy_networks(self) -> list[IPNetwork]:
        """Literal IPs/CIDRs in TRUSTED_PROXY. Names (e.g. compose service `web`) are in hosts."""
        literal = [p for p in self._proxy_parts() if not _is_hostname(p)]
        return _parse_networks(",".join(literal), "TRUSTED_PROXY")

    def trusted_proxy_hosts(self) -> list[str]:
        return [p for p in self._proxy_parts() if _is_hostname(p)]


IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


_HOSTNAME = re.compile(
    r"^(?=.*[A-Za-z])[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9-]+)*$"
)


def _is_hostname(value: str) -> bool:
    # IPv6 literals contain ":" and so never match; plain IPv4/CIDR have no letters.
    return bool(_HOSTNAME.match(value))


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
