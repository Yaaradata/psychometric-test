"""KB CSV loader against a throwaway PostgreSQL (YAA-59).

Needs TEST_DATABASE_URL (a superuser URL for a disposable server, the same variable db/tests
uses); skipped without it. Each test gets a database cloned from one migrated template, and the
loader connects as the real `app_admin` role (no superuser rights), as in production.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from app.kb import load as loader
from app.kb.load import LoadError, load
from tests.test_kb_load import WAVE1, edit, row

BASE = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL is not set")

DB_DIR = Path(__file__).resolve().parents[2] / "db"
PREFIX = f"kbl_{uuid.uuid4().hex[:8]}"
KB_TABLES = (
    "careers career_aliases courses entrance_exams pathway_steps skills deep_dive_sets "
    "action_templates talk_it_over_questions banned_phrases distress_terms distress_screen_text "
    "worry_lines glossary group_subjects"
).split()


def _url(dbname: str, role: str | None = None) -> str:
    assert BASE
    p = urlsplit(BASE)
    query = f"options=-c%20role%3D{role}" if role else ""
    return urlunsplit((p.scheme, p.netloc, "/" + dbname, query, ""))


def _super() -> psycopg.Connection:
    return psycopg.connect(_url("postgres"), autocommit=True)


@pytest.fixture(scope="session")
def template_db() -> Iterator[str]:
    name = f"{PREFIX}_tpl"
    with _super() as c:
        c.execute(f'CREATE DATABASE "{name}"')
    res = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(DB_DIR / "alembic.ini"), "upgrade", "head"],
        env=dict(os.environ, DATABASE_URL=_url(name)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr[-3000:]
    with psycopg.connect(_url(name), autocommit=True) as c:
        for user, roles in (
            ("kb_editor", "editor"),
            ("kb_editor2", "editor"),
            ("kb_checker", "fact_checker"),
            ("kb_checker2", "fact_checker"),
        ):
            c.execute(
                "INSERT INTO admin_user (username, password_hash, roles) "
                "VALUES (%s, '$argon2id$placeholder', ARRAY[%s])",
                (user, roles),
            )
        c.execute(
            "INSERT INTO admin_user (username, password_hash, roles, active) "
            "VALUES ('kb_retired', '$argon2id$placeholder', ARRAY['fact_checker'], false)"
        )
    yield name
    with _super() as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def db(template_db: str) -> Iterator[str]:
    """URL of a fresh migrated database, connecting as app_admin."""
    name = f"{PREFIX}_{uuid.uuid4().hex[:8]}"
    with _super() as c:
        c.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template_db}"')
    yield _url(name, "app_admin")
    with _super() as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def q(url: str, sql: str, *args: object) -> list[tuple[Any, ...]]:
    owner = url.split("?")[0]  # read as the owner: app_admin cannot see everything
    with psycopg.connect(owner) as c:
        return c.execute(sql, args).fetchall()


def counts(url: str) -> dict[str, int]:
    return {t: q(url, f"SELECT count(*) FROM {t}")[0][0] for t in KB_TABLES}


def test_loads_every_row_as_a_draft_and_publishes_nothing(db: str) -> None:
    report = load(WAVE1, "R1", db, author="kb_editor")
    assert report.counts["careers"]["new"] == 59
    assert q(db, "SELECT status, count(*) FROM careers GROUP BY 1") == [("draft", 59)]
    for t in KB_TABLES:
        assert q(db, f"SELECT count(*) FROM {t} WHERE status <> 'draft'") == [(0,)], t
    assert q(db, "SELECT count(*) FROM kb_live_careers") == [(0,)]
    assert q(db, "SELECT count(*) FROM kb_snapshot") == [(0,)]


def test_row_content_is_stored_as_the_sheet_says(db: str) -> None:
    load(WAVE1, "R1", db, author="kb_editor")
    [(title, main, second, groups, tp, subj, release, opened, ai, sha)] = q(
        db,
        "SELECT title, main_area, second_area, eligible_12th_groups, tie_priority, subjects_used, "
        "release, source_url_opened, ai_drafted, content_sha FROM careers WHERE id='CA_DOCTOR'",
    )
    assert (title, main, second, groups) == (
        "Doctor (MBBS)",
        "HLT",
        "PPL",
        ["maths_bio", "pure_sci_bio"],
    )
    assert (release, opened, ai) == ("R1", False, True) and len(sha) == 64
    assert tp >= 1 and "Biology" in subj
    # a course that needs a degree first is open to no 12th group straight from school
    assert q(db, "SELECT eligible_12th_groups FROM courses WHERE id='CO_MBA'") == [([],)]
    assert q(db, "SELECT count(*) FROM pathway_steps WHERE step_no > 20") == [(0,)]
    assert q(db, "SELECT needs_degree_first FROM courses WHERE id='CO_MBA'") == [(True,)]


def test_all_of_wave1_loads_into_the_0010_columns_and_glossary(db: str) -> None:
    """ADR-0013 / YAA-118: nothing the sheets hold for the new columns is dropped."""
    r = load(WAVE1, "R1", db, author="kb_editor")
    assert r.counts["worry_lines"]["new"] == 7 and r.counts["glossary"]["new"] == 1
    assert r.skipped == {"pathway_steps.csv": 354}

    # entrance_exams: kind, high_competition (Y/N/blank), student_answer
    assert q(db, "SELECT kind, count(*) FROM entrance_exams GROUP BY 1 ORDER BY 1") == [
        ("exam", 19),
        ("marks_based", 10),
    ]
    assert q(
        db,
        "SELECT high_competition, count(*) FROM entrance_exams GROUP BY 1 "
        "ORDER BY high_competition NULLS LAST",
    ) == [(False, 9), (None, 20)]
    assert q(
        db,
        "SELECT count(*) FILTER (WHERE student_answer IS NOT NULL), "
        "max(char_length(student_answer)) FROM entrance_exams",
    ) == [(9, 183)]

    # worry_lines: worry_code, label, text, action; concern_code stays NULL
    rows = q(
        db,
        "SELECT id, worry_code, label, left(text, 12), action IS NOT NULL, concern_code "
        "FROM worry_lines ORDER BY id",
    )
    assert len(rows) == 7 and {x[5] for x in rows} == {None}
    assert ("WL_MARKS", "marks", "Marks", "Marks matter", True, None) in rows

    # career_aliases: array order is the rank
    assert q(db, "SELECT count(*) FROM career_aliases") == [(366,)]
    assert q(
        db, "SELECT count(*) FROM career_aliases WHERE cardinality(maps_to_career_ids) = 0"
    ) == [  # noqa: E501
        (0,)
    ]

    # banned_phrases.reason
    assert q(
        db, "SELECT count(*) FILTER (WHERE reason IS NOT NULL), count(*) FROM banned_phrases"
    ) == [  # noqa: E501
        (41, 41)
    ]

    # distress_terms.language from the sheet
    assert q(db, "SELECT language, count(*) FROM distress_terms GROUP BY 1 ORDER BY 1") == [
        ("en", 39),
        ("ta", 47),  # YAA-184: Tamil-script terms load with ASCII ids
        ("tanglish", 19),
    ]

    # courses.needs_degree_first
    assert q(
        db,
        "SELECT id FROM courses WHERE needs_degree_first ORDER BY id",
    ) == [
        (x,) for x in sorted(["CO_BED", "CO_BED_SPECIAL", "CO_LLB_3", "CO_MBA", "CO_MSC", "CO_MSW"])
    ]
    assert q(
        db, "SELECT count(*) FROM courses WHERE needs_degree_first AND eligible_12th_groups <> '{}'"
    ) == [(0,)]  # noqa: E501

    # glossary
    [(gid, term, ans, status)] = q(db, "SELECT id, term, student_answer, status FROM glossary")
    assert gid.startswith("GL_ITI_") and term == "ITI" and status == "draft"
    assert ans.startswith("ITI means")


def test_the_load_is_audited_without_row_content(db: str) -> None:
    load(WAVE1, "R1", db, author="kb_editor")
    rows = q(db, "SELECT actor, target_table, detail FROM audit_log WHERE action='kb_import'")
    assert len(rows) == len(KB_TABLES) and {r[0] for r in rows} == {"kb_editor"}
    assert dict((r[1], r[2]["rows"]) for r in rows)["careers"] == 59


def test_nothing_is_written_when_a_check_fails(db: str, tmp_path: Path) -> None:
    import shutil

    bad = tmp_path / "w"
    shutil.copytree(WAVE1, bad)
    edit(bad, "careers.csv", lambda rs: row(rs, "career_id", "CA_DOCTOR").update(second_area=""))
    with pytest.raises(LoadError):
        load(bad, "R1", db, author="kb_editor")
    assert set(counts(db).values()) == {0}
    assert q(db, "SELECT count(*) FROM audit_log WHERE action='kb_import'") == [(0,)]


def test_nothing_is_written_when_the_database_refuses_a_row(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = loader.build_rows

    def poisoned(tables: dict, release: str) -> dict:  # type: ignore[type-arg]
        rows = real(tables, release)
        rid, content = rows["distress_terms"][-1]
        rows["distress_terms"][-1] = (
            rid,
            {**content, "level": "not_a_level"},
        )  # last table, last row
        return rows

    monkeypatch.setattr(loader, "build_rows", poisoned)
    with pytest.raises(LoadError, match="nothing was written"):
        load(WAVE1, "R1", db, author="kb_editor")
    assert set(counts(db).values()) == {0}  # 400+ rows inserted before the failure are rolled back


def test_unknown_author_is_refused_before_any_write(db: str) -> None:
    with pytest.raises(LoadError, match="not an active admin user"):
        load(WAVE1, "R1", db, author="nobody")
    assert set(counts(db).values()) == {0}


def test_loading_twice_changes_nothing(db: str) -> None:
    load(WAVE1, "R1", db, author="kb_editor")
    again = load(WAVE1, "R1", db, author="kb_editor")
    assert again.counts["careers"] == {"new": 0, "new_version": 0, "updated": 0, "unchanged": 59}
    assert counts(db)["careers"] == 59


def test_an_edited_row_updates_its_open_draft(db: str, tmp_path: Path) -> None:
    import shutil

    load(WAVE1, "R1", db, author="kb_editor")
    new = tmp_path / "w"
    shutil.copytree(WAVE1, new)
    edit(
        new,
        "careers.csv",
        lambda rs: row(rs, "career_id", "CA_DOCTOR").update(what_the_work_is="Treats patients."),
    )
    r = load(new, "R1", db, author="kb_editor2")
    assert r.counts["careers"]["updated"] == 1 and r.counts["careers"]["unchanged"] == 58
    assert q(
        db,
        "SELECT version, what_the_work_is, updated_by = created_by FROM careers "
        "WHERE id='CA_DOCTOR'",
    ) == [(1, "Treats patients.", False)]


def test_approve_all_publishes_in_dev_only_and_an_approved_row_is_never_edited(
    db: str, tmp_path: Path
) -> None:
    import shutil

    r = load(WAVE1, "R1", db, author="kb_editor", approve_as="kb_checker", app_env="dev")
    assert r.approved == r.total_rows - sum(c.get("unchanged", 0) for c in r.counts.values())
    assert q(db, "SELECT status, count(*) FROM careers GROUP BY 1") == [("approved", 59)]
    assert q(db, "SELECT count(*) FROM kb_live_careers") == [(59,)]
    assert (
        q(db, "SELECT count(*) FROM audit_log WHERE action='kb_approve' AND actor='kb_checker'")[0][
            0
        ]
        == r.approved
    )

    new = tmp_path / "w"
    shutil.copytree(WAVE1, new)
    edit(
        new,
        "careers.csv",
        lambda rs: row(rs, "career_id", "CA_DOCTOR").update(what_the_work_is="Treats patients."),
    )
    r2 = load(new, "R1", db, author="kb_editor")
    assert r2.counts["careers"]["new_version"] == 1
    assert q(
        db,
        "SELECT version, status, what_the_work_is FROM careers WHERE id='CA_DOCTOR' "
        "ORDER BY version",
    ) == [
        (1, "approved", "Diagnoses illness, treats patients and advises on health."),
        (2, "draft", "Treats patients."),
    ]


def test_approve_all_is_refused_in_prod_and_writes_nothing(db: str) -> None:
    with pytest.raises(LoadError, match="APP_ENV=prod"):
        load(WAVE1, "R1", db, author="kb_editor", approve_as="kb_checker", app_env="prod")
    assert set(counts(db).values()) == {0}


@pytest.mark.parametrize(
    ("author", "approver", "message"),
    [
        ("kb_editor", "kb_editor2", "is not a fact_checker"),
        ("kb_editor", "kb_retired", "not an active admin user"),
        ("kb_checker", "kb_checker", "must be a different person"),
    ],
)
def test_approve_all_needs_a_different_active_fact_checker(
    db: str, author: str, approver: str, message: str
) -> None:
    with pytest.raises(LoadError, match=message):
        load(WAVE1, "R1", db, author=author, approve_as=approver, app_env="dev")
    assert set(counts(db).values()) == {0}


def test_the_database_still_refuses_a_repeated_tie_priority_at_approval(db: str) -> None:
    """The DB backstop (migration 0007): a repeat that slipped past the checks fails at approval."""
    load(WAVE1, "R1", db, author="kb_editor")
    owner = db.split("?")[0]
    with psycopg.connect(owner) as c:
        c.execute(
            "UPDATE careers SET tie_priority = (SELECT tie_priority FROM careers "
            "WHERE id='CA_DOCTOR') WHERE id='CA_DENTIST'"
        )
        c.commit()
    with pytest.raises(LoadError, match="nothing was written"):
        load(WAVE1, "R1", db, author="kb_editor2", approve_as="kb_checker", app_env="dev")
    assert q(db, "SELECT count(*) FROM careers WHERE status='approved'") == [(0,)]


# --- KB_SEED=wave1 in the compose migrate step (YAA-195) ---------------------------------------


ADMINS = "SELECT count(*) FROM admin_user"
DEV_USERS = ADMINS + " WHERE username IN ('dev_editor','dev_checker_a')"


def _seed_module() -> Any:
    import importlib.util

    path = DB_DIR / "ops" / "migrate_and_seed.py"
    spec = importlib.util.spec_from_file_location("migrate_and_seed", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_seed(mod: Any, db: str, monkeypatch: pytest.MonkeyPatch, app_env: str) -> None:
    # the template already holds 4 active users and the limit is 5: free room for the two dev ones
    with psycopg.connect(db.split("?")[0]) as c:
        c.execute("UPDATE admin_user SET active = false WHERE username LIKE 'kb_%2'")
    monkeypatch.setattr(mod, "WAVE1_DIR", str(WAVE1))
    monkeypatch.setenv("DATABASE_URL_ADMIN", db)
    monkeypatch.setenv("APP_ENV", app_env)
    mod.seed_wave1(db.split("?")[0])


def test_wave1_seed_serves_59_approved_careers_and_a_rerun_changes_nothing(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _seed_module()
    _run_seed(mod, db, monkeypatch, "dev")
    assert q(db, "SELECT status, count(*) FROM careers GROUP BY 1") == [("approved", 59)]
    assert q(db, "SELECT count(*) FROM kb_live_careers") == [(59,)]
    assert q(db, DEV_USERS) == [(2,)]

    # (the loader logs one kb_import audit line per run; nothing else is written again)
    def state() -> tuple[Any, ...]:
        approvals = q(db, "SELECT count(*) FROM audit_log WHERE action = 'kb_approve'")
        return (counts(db), approvals, q(db, ADMINS))

    before = state()
    _run_seed(mod, db, monkeypatch, "test")
    assert state() == before


def test_wave1_seed_refuses_under_prod_and_writes_nothing(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _seed_module()
    for env in ("prod", "staging"):
        with pytest.raises(SystemExit, match="refused"):
            _run_seed(mod, db, monkeypatch, env)
    monkeypatch.delenv("APP_ENV", raising=False)
    assert mod.seed_mode() == "none"  # unset APP_ENV means prod: no seed at all
    assert q(db, "SELECT count(*) FROM careers") == [(0,)]
    assert q(db, DEV_USERS) == [(0,)]
