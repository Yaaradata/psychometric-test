"""kb_rows_at(table, N): the student door to superseded rows for replay (YAA-60, AC-65)."""
import psycopg
import pytest
from psycopg import errors

from conftest import approve, make_career

INSERT_V2 = """INSERT INTO careers (id, version, title, main_area, what_the_work_is, created_by, updated_by,
                                     tie_priority, second_area)
               VALUES ('CA_TEST', 2, 'Second', 'HLT', 'Test work.', %s, %s, 1, 'PPL')"""


def rows_at(conn, table: str, n: int) -> list[dict]:
    conn.rollback()
    return [r[0] for r in conn.execute("SELECT r FROM kb_rows_at(%s, %s) AS r", (table, n))]


def test_student_has_no_grant_on_any_kb_base_table(student, owner):
    tables = [r[0] for r in owner.execute("SELECT table_name FROM kb_tables")]
    assert len(tables) == 22
    for t in tables:
        with pytest.raises(errors.InsufficientPrivilege):
            student.execute(f"SELECT * FROM {t}")
        student.rollback()


def test_student_cannot_read_draft_rows_through_view_or_function(owner, admin, student, team):
    make_career(owner, team["editor"], "CA_DRAFT")
    owner.commit()
    assert student.execute("SELECT id FROM kb_live_careers").fetchall() == []
    assert rows_at(student, "careers", 0) == []
    approve(admin, team["fc_a"], "careers", "CA_DRAFT", 1)  # other id so v1 draft stays elsewhere
    admin.commit()
    make_career(owner, team["editor"], "CA_STILL_DRAFT")
    owner.commit()
    assert [r["id"] for r in rows_at(student, "careers", 1)] == ["CA_DRAFT"]


def test_superseded_row_is_in_old_snapshot_not_in_newest(owner, admin, student, team):
    make_career(owner, team["editor"], title="First")
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    admin.commit()
    admin.execute(INSERT_V2, (team["editor"], team["editor"]))
    admin.commit()
    approve(admin, team["fc_b"], "careers", "CA_TEST", 2)
    admin.commit()

    old = rows_at(student, "careers", 1)
    new = rows_at(student, "careers", 2)
    assert [(r["title"], r["version"]) for r in old] == [("First", 1)]
    assert [(r["title"], r["version"]) for r in new] == [("Second", 2)]
    # snapshot N is stable: asking again gives the same rows
    assert rows_at(student, "careers", 1) == old


def test_rows_carry_no_governance_or_authorship_columns(owner, admin, student, team):
    make_career(owner, team["editor"])
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    admin.commit()
    (row,) = rows_at(student, "careers", 1)
    for col in ("status", "created_by", "approved_by", "checked_by", "editors", "kb_version_to",
                "approved_at", "rejected_reason", "ai_drafted"):
        assert col not in row
    assert {"id", "version", "release", "title", "kb_version_from"} <= row.keys()


def test_r1_connection_never_sees_r2_rows(owner, admin, student, team):
    make_career(owner, team["editor"], "CA_R1", release="R1")
    make_career(owner, team["editor"], "CA_R2", release="R2", tie_priority=2)
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_R1", 1)
    approve(admin, team["fc_a"], "careers", "CA_R2", 1)
    admin.commit()
    student.rollback()
    student.execute("SELECT set_config('app.release', 'R1', false)")
    student.commit()  # a rollback would undo the setting
    assert [r["id"] for r in rows_at(student, "careers", 2)] == ["CA_R1"]
    student.execute("SELECT set_config('app.release', 'R2', false)")
    student.commit()  # a rollback would undo the setting
    assert [r["id"] for r in rows_at(student, "careers", 2)] == ["CA_R1", "CA_R2"]


def test_unknown_table_and_future_snapshot_are_rejected(student):
    with pytest.raises(psycopg.errors.InvalidParameterValue):
        student.execute("SELECT kb_rows_at('admin_user', 0)")
    student.rollback()
    with pytest.raises(psycopg.errors.InvalidParameterValue):
        student.execute("SELECT kb_rows_at('careers', 99)")
    student.rollback()
    with pytest.raises(psycopg.errors.InvalidParameterValue):
        student.execute("SELECT kb_rows_at('careers; DROP TABLE careers', 0)")


def test_migration_0011_down_removes_the_function(owner):
    owner.execute("DROP FUNCTION kb_rows_at(text, bigint)")
    owner.commit()
    assert owner.execute("SELECT count(*) FROM pg_proc WHERE proname = 'kb_rows_at'").fetchone()[0] == 0
