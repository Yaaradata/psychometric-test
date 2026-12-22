"""POST/GET /api/sessions/me/report over in-memory stores (no database in CI)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.ai import contracts as c
from app.builder.core import BuildResult
from app.config import Settings
from app.main import create_app
from app.ratelimit import RateLimiter
from app.report.service import ReportContext, ReportService
from app.report.store import ReportInputs, StoredReport
from app.report.template import fill_template
from app.session.service import SessionService
from tests.builder.conftest import ENGINE_PERSONAS, golden
from tests.conftest import REQUIRED
from tests.fakes import FakeRateStore, FakeStore, FrozenClock

ORIGIN = {"Origin": "https://localhost:3000"}


class MemStore:
    def __init__(self) -> None:
        self.profiles: dict[UUID, ReportInputs] = {}
        self.reports: dict[UUID, StoredReport] = {}
        self.saves = 0
        self.ratings: dict[str, int] = {}

    async def inputs(self, session_id: UUID) -> ReportInputs | None:
        return self.profiles.get(session_id)

    async def get(self, session_id: UUID) -> StoredReport | None:
        r = self.reports.get(session_id)
        return None if r is None else replace(r, ratings=dict(self.ratings))

    async def save(
        self, session_id: UUID, *, result: BuildResult, source: str, test_version: str,
        parts: list[dict[str, Any]], questions: list[str], nudge: bool,
    ) -> StoredReport:  # fmt: skip
        self.saves += 1
        inp = self.profiles[session_id]
        self.reports[session_id] = StoredReport(
            uuid4(), source, test_version, parts, questions, nudge, dict(result.container),
            inp.profile, {},
        )  # fmt: skip
        return self.reports[session_id]


class StubGateway:
    """Returns the template parts as the model's reply (valid by construction)."""

    def __init__(self, ok: bool, output: dict[str, Any] | None = None) -> None:
        self.ok, self.output, self.calls = ok, output, 0

    async def run(self, req: c.AiRequest) -> c.AiOutcome:
        self.calls += 1
        status = "ok" if self.ok else "error"
        fallback = "none" if self.ok else "template"
        return c.AiOutcome(self.ok, self.output if self.ok else None, status, 1, fallback)


class Env:
    def __init__(self, client: TestClient, store: MemStore, sid: UUID, token: str, sessions: Any):
        self.client, self.store, self.sid, self.token, self.sessions = (
            client, store, sid, token, sessions,
        )  # fmt: skip

    def call(self, method: str, token: str | None = None) -> Any:
        h = {**ORIGIN, "X-Session": self.token if token is None else token}
        return self.client.request(method, "/api/sessions/me/report", headers=h)

    def set_state(self, state: str) -> None:
        self.sessions.rows[self.sid] = replace(self.sessions.rows[self.sid], state=state)


def make_env(
    monkeypatch: pytest.MonkeyPatch, snapshot: Any, templates: Any, rules: Any,
    gateway: StubGateway | None,
) -> Iterator[Env]:  # fmt: skip
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    sessions, clock = FakeStore(), FrozenClock()
    store = MemStore()
    prompt = app.state.prompts["report"]

    async def ctx() -> ReportContext:
        return ReportContext(
            snapshot=snapshot, kb_version=1, rules=rules, templates=templates,
            test_version="quiz@1|kb@1|rules@1.0|prompts@1.0", gateway=gateway, prompt=prompt,
        )  # fmt: skip

    app.state.session_service = SessionService(sessions, settings, clock)
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, clock)
    app.state.report_service = ReportService(store, ctx)
    with TestClient(app) as client:
        r = client.post("/api/sessions", headers=ORIGIN)
        token = r.cookies["cg_session"]
        client.cookies.clear()
        (sid,) = sessions.rows
        store.profiles[sid] = ReportInputs(
            golden("divya")["input"]["profile"], ["constraints.study_years"], ["Is NEET hard?"]
        )
        sessions.rows[sid] = replace(sessions.rows[sid], state="BUILDING")
        yield Env(client, store, sid, token, sessions)


@pytest.fixture
def template_env(
    monkeypatch: pytest.MonkeyPatch, snapshot: Any, templates: Any, rules: Any
) -> Iterator[Env]:
    yield from make_env(monkeypatch, snapshot, templates, rules, None)


def test_needs_a_session(template_env: Env) -> None:
    assert template_env.call("POST", token="nope").status_code == 401
    assert template_env.call("GET", token="nope").status_code == 401


def test_post_builds_the_template_report_in_the_contract_shape(template_env: Env) -> None:
    r = template_env.call("POST")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["source"] == "template"
    assert b["test_version"].startswith("quiz@1|kb@1")
    assert {"part1", "part2", "part4", "part5", "part6", "part7"} <= {
        k for k, v in b["parts"].items() if v
    }
    assert all(set(v) == {"title", "text"} for v in b["parts"].values() if v)
    assert b["container"]["main_career_id"]
    assert b["pathways"]["main"]["steps"] and len(b["pathways"]["alternatives"]) == 2
    assert b["interest_scores"] == sorted(b["interest_scores"], key=lambda s: -s["score"])
    assert b["questions"] == ["Is NEET hard?"]
    assert b["nudge"] is False
    assert b["ratings"] == {"clarity_before": None, "clarity_after": None, "sounds_like_you": None}
    assert r.headers["cache-control"] == "no-store"


def test_post_is_idempotent_and_get_reopens(template_env: Env) -> None:
    first = template_env.call("POST").json()
    second = template_env.call("POST").json()
    assert second["report_id"] == first["report_id"] and template_env.store.saves == 1
    got = template_env.call("GET")
    assert got.status_code == 200 and got.json()["report_id"] == first["report_id"]


def test_ratings_show_in_the_report(template_env: Env) -> None:
    template_env.call("POST")
    template_env.store.ratings["sounds_like_you"] = 4
    assert template_env.call("GET").json()["ratings"]["sounds_like_you"] == 4


def test_get_before_a_report_is_404(template_env: Env) -> None:
    assert template_env.call("GET").status_code == 404


def test_post_before_building_is_a_state_conflict(template_env: Env) -> None:
    template_env.set_state("CONVERSATION")
    r = template_env.call("POST")
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"


def test_post_without_a_stored_profile_is_a_state_conflict(template_env: Env) -> None:
    template_env.store.profiles.clear()
    assert template_env.call("POST").status_code == 409


def test_paused_distress_is_409_session_paused(template_env: Env) -> None:
    template_env.call("POST")
    template_env.set_state("PAUSED_DISTRESS")
    for m in ("POST", "GET"):
        r = template_env.call(m)
        assert r.status_code == 409 and r.json()["error"]["code"] == "SESSION_PAUSED"


def test_nudge_when_four_stage_slots_are_unknown(template_env: Env) -> None:
    template_env.store.profiles[template_env.sid] = replace(
        template_env.store.profiles[template_env.sid],
        unknown_slots=["a", "b", "c", "d"],
    )
    assert template_env.call("POST").json()["nudge"] is True


def test_ai_off_or_failing_gives_the_template(
    monkeypatch: pytest.MonkeyPatch, snapshot: Any, templates: Any, rules: Any
) -> None:
    gw = StubGateway(ok=False)
    (env,) = list(_one(make_env(monkeypatch, snapshot, templates, rules, gw)))
    b = env.call("POST").json()
    assert b["source"] == "template" and gw.calls == 1


def test_ai_reply_is_used_once_and_never_called_again(
    monkeypatch: pytest.MonkeyPatch, snapshot: Any, templates: Any, rules: Any
) -> None:
    inp = ReportInputs(golden("divya")["input"]["profile"], [], [])
    from app.builder import build
    from app.report.doc import build_report_doc

    doc = build_report_doc(build(inp.profile, snapshot).container, inp.profile, snapshot)
    tpl = fill_template(doc, templates, rules)
    output = {k: (None if p is None else {"text": p.text, "ids_used": list(p.ids_used)})
              for k, p in tpl.items()}  # fmt: skip
    gw = StubGateway(ok=True, output=output)
    (env,) = list(_one(make_env(monkeypatch, snapshot, templates, rules, gw)))
    env.store.profiles[env.sid] = inp
    first = env.call("POST").json()
    assert first["source"] == "ai"
    env.call("POST")
    assert gw.calls == 1


def _one(gen: Iterator[Env]) -> Iterator[Env]:
    yield next(gen)
    gen.close()  # type: ignore[attr-defined]


def test_every_persona_builds(template_env: Env) -> None:
    for name in ENGINE_PERSONAS:
        template_env.store.reports.clear()
        template_env.store.profiles[template_env.sid] = ReportInputs(
            golden(name)["input"]["profile"]
        )
        r = template_env.call("POST")
        assert r.status_code == 200, (name, r.text)
