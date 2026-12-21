"""One test per rule of YAA-58 (docs/architecture.md section 6; threat model C1, C5, C7-C9, C14)."""

import ast
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import Settings
from app.db.admin import admin_engine
from app.db.student import student_engine
from app.main import create_app

ORIGIN = "https://localhost:3000"
OK_HEADERS = {"Origin": ORIGIN}
STUDENT_URL = "postgresql+psycopg://app_student:x@localhost/db"
ADMIN_URL = "postgresql+psycopg://app_admin:x@localhost/db"


class Answer(BaseModel):
    text: str = Field(max_length=500)
    n: int = 0


def make_app(env: pytest.MonkeyPatch, **overrides: str) -> FastAPI:
    env.setenv("DATABASE_URL_STUDENT", STUDENT_URL)
    env.setenv("DATABASE_URL_ADMIN", ADMIN_URL)
    for k, v in overrides.items():
        env.setenv(k, v)
    app = create_app(Settings(_env_file=None))
    student = APIRouter()

    @student.post("/api/sessions/me/answers")
    async def answer(body: Answer) -> dict[str, bool]:
        return {"ok": True}

    @student.get("/api/probe/student-pool")
    async def student_pool(
        engine: Annotated[AsyncEngine, Depends(student_engine)],
    ) -> dict[str, str]:
        return {"user": engine.url.username or ""}

    admin = APIRouter()

    @admin.get("/api/admin/ping")
    async def ping(engine: Annotated[AsyncEngine, Depends(admin_engine)]) -> dict[str, str]:
        return {"user": engine.url.username or ""}

    @admin.post("/api/admin/kb/import")
    async def imp() -> dict[str, bool]:
        return {"ok": True}

    @student.get("/api/probe/uses-admin-pool")
    async def wrong(engine: Annotated[AsyncEngine, Depends(admin_engine)]) -> dict[str, str]:
        return {"user": engine.url.username or ""}

    @student.get("/api/probe/boom")
    async def boom() -> None:
        raise RuntimeError("failed for asha@example.com 98765 43210")

    app.include_router(student)
    app.include_router(admin)
    return app


@pytest.fixture
def app(env: pytest.MonkeyPatch) -> FastAPI:
    return make_app(env)


@pytest.fixture
def c(app: FastAPI) -> TestClient:
    # TestClient peer is "testclient", not an IP; tests set the peer explicitly where needed.
    return TestClient(app, raise_server_exceptions=False)


# --- C8 origin -------------------------------------------------------------------------------
def test_cross_origin_post_is_403(c: TestClient) -> None:
    r = c.post(
        "/api/sessions/me/answers", json={"text": "hi"}, headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "ORIGIN_REJECTED"


def test_post_without_origin_is_403(c: TestClient) -> None:
    assert c.post("/api/sessions/me/answers", json={"text": "hi"}).status_code == 403


def test_same_origin_post_passes_and_get_needs_no_origin(c: TestClient) -> None:
    assert (
        c.post("/api/sessions/me/answers", json={"text": "hi"}, headers=OK_HEADERS).status_code
        == 200
    )
    assert c.get("/api/health").status_code == 200


def test_student_write_must_be_json(c: TestClient) -> None:
    r = c.post(
        "/api/sessions/me/answers",
        content=b"text=hi",
        headers={**OK_HEADERS, "Content-Type": "text/plain"},
    )
    assert r.status_code == 422


# --- C5 limits -------------------------------------------------------------------------------
def test_17kb_body_is_413(c: TestClient) -> None:
    r = c.post(
        "/api/sessions/me/answers",
        content=b"x" * (17 * 1024),
        headers={**OK_HEADERS, "Content-Type": "application/json"},
    )
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_streamed_body_without_content_length_is_413(c: TestClient) -> None:
    def gen() -> Iterator[bytes]:
        for _ in range(20):
            yield b"x" * 1024

    r = c.post(
        "/api/sessions/me/answers",
        content=gen(),
        headers={**OK_HEADERS, "Content-Type": "application/json"},
    )
    assert r.status_code == 413


def test_501_char_text_is_422_text_too_long_without_echo(c: TestClient) -> None:
    text = "SECRETWORD" + "a" * 491
    r = c.post("/api/sessions/me/answers", json={"text": text}, headers=OK_HEADERS)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "TEXT_TOO_LONG"
    assert "SECRETWORD" not in r.text


def test_500_char_text_is_accepted(c: TestClient) -> None:
    r = c.post("/api/sessions/me/answers", json={"text": "a" * 500}, headers=OK_HEADERS)
    assert r.status_code == 200


# --- C9 non-echoing 422 ----------------------------------------------------------------------
def test_422_never_contains_submitted_value(c: TestClient) -> None:
    r = c.post(
        "/api/sessions/me/answers",
        json={"text": "ok", "n": "9876543210-private"},
        headers=OK_HEADERS,
    )
    assert r.status_code == 422
    assert "9876543210-private" not in r.text
    body = r.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"]["fields"] == [{"path": "n", "type": "int_parsing"}]


def test_malformed_json_422_does_not_echo(c: TestClient) -> None:
    r = c.post(
        "/api/sessions/me/answers",
        content=b'{"text": "leak-me",',
        headers={**OK_HEADERS, "Content-Type": "application/json"},
    )
    assert r.status_code == 422
    assert "leak-me" not in r.text


# --- C9 logger -------------------------------------------------------------------------------
def test_log_line_never_has_body_phone_or_email(
    c: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    c.post(
        "/api/sessions/me/answers?email=asha@example.com",
        json={"text": "call me on 9876543210 or asha@example.com"},
        headers=OK_HEADERS,
    )
    c.post(
        "/api/sessions/me/answers",
        json={"text": "a" * 600, "n": "+91 98765 43210"},
        headers=OK_HEADERS,
    )
    c.get("/api/probe/boom")
    out = capsys.readouterr().out
    lines = [json.loads(x) for x in out.splitlines() if x.strip()]
    assert len(lines) >= 4
    for needle in ("9876543210", "98765", "asha", "example.com", "call me", "aaaaaaaa"):
        assert needle not in out
    access = [x for x in lines if x["msg"] == "request"]
    assert {"method", "path", "status", "duration_ms", "request_id"} <= set(access[0])
    assert all("?" not in x["path"] for x in access)


def test_log_scrubber_masks_email_and_phone_in_messages(capsys: pytest.CaptureFixture[str]) -> None:
    from app.safety.logging import ERROR_LOGGER, configure_logging

    configure_logging()
    logging.getLogger(ERROR_LOGGER).error("oops asha@example.com and +91 98765 43210")
    out = capsys.readouterr().out
    assert "asha" not in out and "98765" not in out and "[email]" in out and "[phone]" in out


def test_uvicorn_access_log_is_off(app: FastAPI) -> None:
    assert logging.getLogger("uvicorn.access").disabled is True


def test_unhandled_error_is_500_internal_without_detail(c: TestClient) -> None:
    r = c.get("/api/probe/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL"
    assert "asha" not in r.text


# --- C7 admin CIDR ---------------------------------------------------------------------------
def test_admin_route_from_non_allowed_ip_is_404(env: pytest.MonkeyPatch) -> None:
    app = make_app(env)
    r = TestClient(app, client=("203.0.113.9", 5000)).get("/api/admin/ping")
    assert r.status_code == 404
    unknown = TestClient(app, client=("203.0.113.9", 5000)).get("/api/nope")
    assert r.json()["error"]["code"] == unknown.json()["error"]["code"]  # indistinguishable


def test_admin_route_from_allowed_ip_is_served(env: pytest.MonkeyPatch) -> None:
    app = make_app(env)
    r = TestClient(app, client=("127.0.0.1", 5000)).get("/api/admin/ping")
    assert r.status_code == 200
    assert r.json() == {"user": "app_admin"}


def test_admin_post_is_origin_checked_and_cidr_first(env: pytest.MonkeyPatch) -> None:
    app = make_app(env)
    outside = TestClient(app, client=("203.0.113.9", 1))
    assert outside.post("/api/admin/kb/import", headers=OK_HEADERS).status_code == 404
    inside = TestClient(app, client=("127.0.0.1", 1))
    assert inside.post("/api/admin/kb/import").status_code == 403
    assert inside.post("/api/admin/kb/import", headers=OK_HEADERS).status_code == 200


# --- C8 one trusted hop ----------------------------------------------------------------------
def test_xff_ignored_unless_peer_is_trusted_proxy(env: pytest.MonkeyPatch) -> None:
    app = make_app(env, TRUSTED_PROXY="10.0.0.5")
    spoof = {"X-Forwarded-For": "127.0.0.1"}
    # untrusted peer claims to be localhost via XFF: ignored
    assert (
        TestClient(app, client=("203.0.113.9", 1)).get("/api/admin/ping", headers=spoof).status_code
        == 404
    )
    # trusted proxy forwards a client outside the list: 404; inside: 200
    proxy = TestClient(app, client=("10.0.0.5", 1))
    assert (
        proxy.get("/api/admin/ping", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 404
    )
    assert proxy.get("/api/admin/ping", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 200
    # only the proxy's own (last) hop counts; a spoofed earlier entry does not help
    assert (
        proxy.get(
            "/api/admin/ping", headers={"X-Forwarded-For": "127.0.0.1, 203.0.113.9"}
        ).status_code
        == 404
    )


def test_bad_cidr_stops_startup(env: pytest.MonkeyPatch) -> None:
    env.setenv("ADMIN_ALLOWED_CIDRS", "not-a-cidr")
    with pytest.raises(PydanticValidationError):
        Settings(_env_file=None)


# --- C1 two pools ----------------------------------------------------------------------------
def test_student_dependency_resolves_only_the_student_pool(env: pytest.MonkeyPatch) -> None:
    app = make_app(env)
    r = TestClient(app).get("/api/probe/student-pool")
    assert r.json() == {"user": "app_student"}


def test_student_route_cannot_resolve_admin_pool(env: pytest.MonkeyPatch) -> None:
    app = make_app(env)
    r = TestClient(app, client=("127.0.0.1", 1), raise_server_exceptions=False).get(
        "/api/probe/uses-admin-pool"
    )
    assert r.status_code == 404  # admin_engine refuses outside /api/admin/


def test_student_modules_do_not_import_admin_pool() -> None:
    root = Path(__file__).resolve().parents[1] / "app"
    student_dirs = ["routers", "session", "conversation", "quiz", "report", "builder", "matching"]
    banned = {"app.db.admin", "app.db.pools"}
    offenders: list[str] = []
    files = [f for d in student_dirs for f in (root / d).rglob("*.py")]
    files.append(root / "kb" / "read.py")
    for f in files:
        if not f.exists() or "admin" in f.relative_to(root).parts:
            continue
        for node in ast.walk(ast.parse(f.read_text())):
            names = []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if banned & set(names):
                offenders.append(str(f.relative_to(root)))
    assert offenders == []


# --- C14 -------------------------------------------------------------------------------------
def test_x_session_refused_when_prod(env: pytest.MonkeyPatch) -> None:
    app = make_app(env, APP_ENV="prod")
    r = TestClient(app).get("/api/health", headers={"X-Session": "abc"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_x_session_not_blocked_by_safety_layer_in_dev(env: pytest.MonkeyPatch) -> None:
    app = make_app(env, APP_ENV="dev")
    assert TestClient(app).get("/api/health", headers={"X-Session": "abc"}).status_code == 200


def test_every_response_has_request_id(c: TestClient) -> None:
    r = c.get("/api/health")
    assert len(r.headers["x-request-id"]) == 32


def test_adminx_is_not_an_admin_path_and_gets_student_limit(c: TestClient) -> None:
    r = c.post(
        "/api/adminx",
        content=b"x" * (17 * 1024),
        headers={**OK_HEADERS, "Content-Type": "application/json"},
    )
    assert r.status_code == 413


def test_trusted_proxy_without_xff_is_unknown_client_so_admin_404(env: pytest.MonkeyPatch) -> None:
    app = make_app(env, TRUSTED_PROXY="10.0.0.5", ADMIN_ALLOWED_CIDRS="10.1.0.0/24")
    assert TestClient(app, client=("10.0.0.5", 1)).get("/api/admin/ping").status_code == 404


def test_last_xff_header_line_wins(env: pytest.MonkeyPatch) -> None:
    app = make_app(env, TRUSTED_PROXY="10.0.0.5")
    r = TestClient(app, client=("10.0.0.5", 1)).get(
        "/api/admin/ping",
        headers=[("X-Forwarded-For", "127.0.0.1"), ("X-Forwarded-For", "203.0.113.9")],
    )
    assert r.status_code == 404


def test_admin_cidr_overlapping_proxy_stops_startup(env: pytest.MonkeyPatch) -> None:
    env.setenv("TRUSTED_PROXY", "10.0.0.5")
    env.setenv("ADMIN_ALLOWED_CIDRS", "10.0.0.0/24")
    with pytest.raises(PydanticValidationError):
        Settings(_env_file=None)


def test_422_path_does_not_echo_client_chosen_keys(c: TestClient) -> None:
    r = c.post(
        "/api/sessions/me/answers", json={"text": "ok", "asha@example.com": 1}, headers=OK_HEADERS
    )
    assert r.status_code in (200, 422)
    assert "asha" not in r.text


def test_trusted_proxy_may_be_a_service_name(env: pytest.MonkeyPatch) -> None:
    # "localhost" stands in for the compose service name; it resolves to 127.0.0.1 / ::1.
    app = make_app(env, TRUSTED_PROXY="localhost", ADMIN_ALLOWED_CIDRS="192.0.2.0/24")
    proxy = TestClient(app, client=("127.0.0.1", 1))
    assert proxy.get("/api/admin/ping", headers={"X-Forwarded-For": "192.0.2.7"}).status_code == 200
    assert (
        proxy.get("/api/admin/ping", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 404
    )


def test_unresolvable_proxy_name_trusts_nothing(env: pytest.MonkeyPatch) -> None:
    app = make_app(env, TRUSTED_PROXY="no-such-host.invalid", ADMIN_ALLOWED_CIDRS="192.0.2.0/24")
    r = TestClient(app, client=("127.0.0.1", 1)).get(
        "/api/admin/ping", headers={"X-Forwarded-For": "192.0.2.7"}
    )
    assert r.status_code == 404
