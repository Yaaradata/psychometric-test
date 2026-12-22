"""Request safety middleware (pure ASGI). Order of checks, cheapest and most hiding first:

1. request id, client IP (C8: one trusted proxy hop)
2. `X-Session` refused when APP_ENV=prod (C14)
3. `/api/admin/*` is 404 outside ADMIN_ALLOWED_CIDRS (C7)
4. non-GET needs `Origin == PUBLIC_ORIGIN` (C8); student writes with a body must be JSON
5. body size limit (C5): 16 KB student, MAX_IMPORT_BYTES admin
Then one redacted JSON log line and one OpenTelemetry span per request (C9).
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import time
import uuid
from typing import Any

from opentelemetry import trace
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import IPNetwork, Settings
from app.safety.errors import error_response
from app.safety.logging import ACCESS_LOGGER, ERROR_LOGGER, scrub
from app.safety.paths import is_admin_path

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_tracer = trace.get_tracer("career-guide-api")
_access = logging.getLogger(ACCESS_LOGGER)
_error = logging.getLogger(ERROR_LOGGER)


def _header(scope: Scope, name: bytes) -> str | None:
    for k, v in scope["headers"]:
        if k == name:
            return str(v.decode("latin-1"))
    return None


def _parse_ip(value: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip()) if value else None
    except ValueError:
        return None


def client_ip(
    scope: Scope, trusted: list[IPNetwork]
) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Socket peer, or one hop of X-Forwarded-For only when the peer is the trusted proxy.

    The proxy overwrites the header, so its last entry is the one it added. Anything the
    client sent earlier in the chain is ignored.
    """
    peer_host = scope["client"][0] if scope.get("client") else None
    peer = _parse_ip(peer_host)
    if peer is not None and any(peer in net for net in trusted):
        # The proxy overwrites the header. Use the last header line and its last entry.
        lines = [v.decode("latin-1") for k, v in scope["headers"] if k == b"x-forwarded-for"]
        # No usable hop from the trusted proxy: unknown client (fails closed), never the proxy.
        return _parse_ip(lines[-1].split(",")[-1]) if lines else None
    return peer


class TrustedProxies:
    """Literal networks plus service names resolved through DNS, cached for 30 s (C8).

    A name that cannot be resolved trusts nothing, so the fail-closed rule applies.
    """

    TTL = 30.0

    def __init__(self, networks: list[IPNetwork], hosts: list[str]) -> None:
        self._networks = networks
        self._hosts = hosts
        self._resolved: list[IPNetwork] = []
        self._at = float("-inf")

    def networks(self) -> list[IPNetwork]:
        if self._hosts and time.monotonic() - self._at > self.TTL:
            found: list[IPNetwork] = []
            for host in self._hosts:
                try:
                    for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM):
                        found.append(ipaddress.ip_network(info[4][0], strict=False))
                except (OSError, ValueError):
                    continue
            self._resolved = found
            self._at = time.monotonic()
        return self._networks + self._resolved


class RequestSafetyMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.s = settings
        self.admin_nets = settings.admin_networks()
        self.trusted = TrustedProxies(
            settings.trusted_proxy_networks(), settings.trusted_proxy_hosts()
        )
        self.origin = settings.public_origin.rstrip("/")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        ip = client_ip(scope, self.trusted.networks())
        scope["state"]["client_ip"] = str(ip) if ip is not None else None  # rate-limit key input
        start = time.perf_counter()
        method: str = scope["method"]
        path: str = scope["path"]  # no query string
        status = 500
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                status = message["status"]
                started = True
                message.setdefault("headers", []).append((b"x-request-id", rid.encode()))
            await send(message)

        with _tracer.start_as_current_span("http.request") as span:
            span.set_attribute("http.request.method", method)
            span.set_attribute("url.path", scrub(path)[:200])
            span.set_attribute("request.id", rid)
            try:
                early = self._check(scope, rid)
                if early is not None:
                    await early(scope, receive, send_wrapper)
                else:
                    body_receive = await self._limited_receive(scope, receive, send_wrapper, rid)
                    if body_receive is not None:
                        await self.app(scope, body_receive, send_wrapper)
            except Exception as exc:  # noqa: BLE001 - last line of defence; logged by type only
                _error.error(
                    "unhandled error",
                    extra={"fields": {"request_id": rid, "exc_type": type(exc).__name__}},
                )
                if not started:
                    await error_response(500, "INTERNAL", rid)(scope, receive, send_wrapper)
            span.set_attribute("http.response.status_code", status)
            _access.info(
                "request",
                extra={
                    "fields": {
                        "method": method,
                        "path": scrub(path)[:200],
                        "status": status,
                        "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                        "request_id": rid,
                    }
                },
            )

    def _check(self, scope: Scope, rid: str) -> Any:
        method: str = scope["method"]
        path: str = scope["path"]
        if self.s.app_env == "prod" and _header(scope, b"x-session") is not None:
            return error_response(401, "UNAUTHENTICATED", rid)  # C14
        if is_admin_path(path):
            ip = _parse_ip(scope["state"].get("client_ip"))
            if ip is None or not any(ip in net for net in self.admin_nets):
                return error_response(404, "NOT_FOUND", rid)  # C7: same as an unknown route
        if method not in _SAFE_METHODS:
            origin = _header(scope, b"origin")
            if origin is None or origin.rstrip("/") != self.origin:
                return error_response(403, "ORIGIN_REJECTED", rid)
        return None

    async def _limited_receive(
        self, scope: Scope, receive: Receive, send: Send, rid: str
    ) -> Receive | None:
        """Read the body up to the limit, then replay it. Returns None if a response was sent."""
        method: str = scope["method"]
        if method in _SAFE_METHODS:
            return receive
        is_admin = is_admin_path(scope["path"])
        limit = self.s.max_import_bytes if is_admin else self.s.max_student_body_bytes
        declared = _header(scope, b"content-length")
        too_large = error_response(413, "PAYLOAD_TOO_LARGE", rid)
        if (
            declared is not None
            and declared.isascii()
            and declared.isdigit()
            and int(declared) > limit
        ):
            await too_large(scope, receive, send)
            return None
        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return receive
            body = message.get("body", b"")
            total += len(body)
            if total > limit:
                await too_large(scope, receive, send)
                return None
            chunks.append(body)
            if not message.get("more_body", False):
                break
        data = b"".join(chunks)
        if not is_admin and data:
            ctype = (_header(scope, b"content-type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                await error_response(422, "VALIDATION_ERROR", rid, {"fields": []})(
                    scope, receive, send
                )
                return None
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()

        return replay
