"""Admin ops rules that need no database (YAA-180): guards, CSV guard, paths in the contract."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.admin.ops import csv_cell, to_csv
from app.config import Settings
from app.main import create_app

ORIGIN = "https://localhost:3000"
OPENAPI = Path(__file__).resolve().parents[1] / "openapi.yaml"


@pytest.fixture
def client(env: pytest.MonkeyPatch) -> Iterator[TestClient]:
    env.setenv("DATABASE_URL_ADMIN", "postgresql+psycopg://app_admin:x@localhost/db")
    env.setenv("DATABASE_URL_STUDENT", "postgresql+psycopg://app_student:x@localhost/db")
    with TestClient(create_app(Settings(_env_file=None)), client=("127.0.0.1", 5000)) as c:
        yield c


@pytest.mark.parametrize("lead", ["=", "+", "-", "@", "\t", "\r"])
def test_csv_cells_starting_with_a_formula_character_get_a_quote(lead: str) -> None:
    assert csv_cell(f"{lead}cmd") == f"'{lead}cmd"
    assert csv_cell("fine") == "fine" and csv_cell(None) == ""


def test_csv_export_has_a_header_and_guards_every_cell() -> None:
    out = to_csv([{"masked_text": "=1+1", "stage": "final_year", "created_at": "2026-12-22"}])
    assert out.splitlines() == [
        "masked_text,stage,group,degree,created_at",
        "'=1+1,final_year,,,2026-12-22",
    ]


def test_every_ops_route_is_served_and_in_the_contract() -> None:
    spec = yaml.safe_load(OPENAPI.read_text())["paths"]
    for path in (
        "/api/admin/logs/{log}", "/api/admin/flagged-sessions",
        "/api/admin/flagged-sessions/{flag_id}/review", "/api/admin/users",
        "/api/admin/users/{username}", "/api/admin/password", "/api/admin/config",
        "/api/admin/metrics",
    ):  # fmt: skip
        assert path in spec


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/admin/logs/unmatched-ideas"), ("GET", "/api/admin/flagged-sessions"),
        ("POST", "/api/admin/flagged-sessions/x/review"), ("GET", "/api/admin/users"),
        ("POST", "/api/admin/users"), ("PUT", "/api/admin/users/x"),
        ("GET", "/api/admin/config"), ("PUT", "/api/admin/config"), ("GET", "/api/admin/metrics"),
    ],
)  # fmt: skip
def test_no_session_is_401(client: TestClient, method: str, path: str) -> None:
    r = client.request(method, path, headers={"Origin": ORIGIN})
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_password_with_neither_token_nor_session_is_401(client: TestClient) -> None:
    r = client.post(
        "/api/admin/password", headers={"Origin": ORIGIN}, json={"new_password": "x" * 14}
    )
    assert r.status_code == 401


def test_password_422_never_echoes_the_value(client: TestClient) -> None:
    r = client.post(
        "/api/admin/password", headers={"Origin": ORIGIN}, json={"new_password": "p" * 300}
    )
    assert r.status_code == 422 and "pppp" not in r.text


def test_outside_the_admin_network_the_ops_routes_are_404(client: TestClient) -> None:
    other = TestClient(client.app, client=("203.0.113.9", 5000))
    assert other.get("/api/admin/metrics").status_code == 404
    assert other.post("/api/admin/password", json={}, headers={"Origin": ORIGIN}).status_code == 404
