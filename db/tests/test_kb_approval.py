"""KB approval integrity (ADR-0008, threat model C2/C10)."""
from pathlib import Path

import psycopg
import pytest
from psycopg import errors

from conftest import approve, audit_approve, make_admin, make_career

SEED = Path(__file__).resolve().parent.parent / "seed" / "dev_seed.sql"


def kb_tables(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT table_name FROM kb_tables ORDER BY 1")]


def approved_count(conn) -> int:
    return sum(conn.execute(f"SELECT count(*) FROM {t} WHERE status = 'approved'").fetchone()[0]
               for t in kb_tables(conn))


def test_there_are_22_kb_tables_each_with_a_live_view(owner):
    tables = kb_tables(owner)
    assert len(tables) == 22   # 21 from 0003 + glossary from 0010 (ADR-0013)
    views = {r[0] for r in owner.execute(
        "SELECT viewname FROM pg_views WHERE schemaname = 'public' AND viewname LIKE 'kb_live_%'")}
    assert views == {f"kb_live_{t}" for t in tables}


def test_seeding_produces_zero_approved_rows(owner):
    owner.execute(SEED.read_text())
    owner.commit()
    assert owner.execute("SELECT count(*) FROM careers").fetchone()[0] == 2
    assert approved_count(owner) == 0
    assert owner.execute("SELECT kb_current_snapshot()").fetchone()[0] == 0


def test_seed_cannot_insert_approved_rows(owner, team):
    with pytest.raises(errors.CheckViolation, match="inserted as draft"):
        owner.execute(
            """INSERT INTO careers (id, title, main_area, what_the_work_is, status, created_by, updated_by)
               VALUES ('CA_X', 'X', 'HLT', 'x', 'approved', %s, %s)""", (team["editor"], team["editor"]))


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_bare_update_to_approved_fails(request, team, role):
    owner = request.getfixturevalue("owner")
    make_career(owner, team["editor"])
    owner.commit()
    conn = request.getfixturevalue(role)
    with pytest.raises(errors.CheckViolation, match="approved_by is required"):
        conn.execute("UPDATE careers SET status = 'approved' WHERE id = 'CA_TEST'")
    conn.rollback()
    assert approved_count(owner) == 0


def test_update_with_approver_but_no_audit_row_fails_at_commit(owner, admin, team):
    make_career(owner, team["editor"])
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1, with_audit=False)
    with pytest.raises(errors.IntegrityConstraintViolation, match="no kb_approve audit row"):
        admin.commit()
    assert approved_count(owner) == 0


def test_audit_row_from_another_transaction_does_not_count(owner, admin, team):
    make_career(owner, team["editor"])
    audit_approve(owner, team["fc_a"], "careers", "CA_TEST", 1)   # committed separately
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1, with_audit=False)
    with pytest.raises(errors.IntegrityConstraintViolation, match="no kb_approve audit row"):
        admin.commit()


def test_self_approval_by_author_fails(owner, admin, team):
    make_career(owner, team["fc_a"])                 # fact checker A drafted it
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    with pytest.raises(errors.IntegrityConstraintViolation, match="SELF_APPROVAL"):
        admin.commit()
    assert approved_count(owner) == 0


def test_self_approval_by_last_editor_fails(owner, admin, team):
    make_career(owner, team["editor"])
    owner.execute("UPDATE careers SET title = 'Edited', updated_by = %s WHERE id = 'CA_TEST'", (team["fc_a"],))
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    with pytest.raises(errors.IntegrityConstraintViolation, match="SELF_APPROVAL"):
        admin.commit()


def test_self_approval_by_earlier_editor_fails(owner, admin, team):
    """RC1: fact checker A edits, editor edits again; A is no longer the last editor."""
    make_career(owner, team["editor"])
    owner.execute("UPDATE careers SET title = 'By A', updated_by = %s WHERE id = 'CA_TEST'", (team["fc_a"],))
    owner.execute("UPDATE careers SET title = 'By editor', updated_by = %s WHERE id = 'CA_TEST'", (team["editor"],))
    owner.commit()
    assert owner.execute("SELECT editors FROM careers WHERE id = 'CA_TEST'").fetchone()[0] == \
        [team["editor"], team["fc_a"]]
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    with pytest.raises(errors.IntegrityConstraintViolation, match="SELF_APPROVAL"):
        admin.commit()
    assert approved_count(owner) == 0
    approve(admin, team["fc_b"], "careers", "CA_TEST", 1)     # a checker who never touched it can
    admin.commit()
    assert approved_count(owner) == 1


@pytest.mark.parametrize("col,val", [("created_by", "fc_b"), ("created_at", None)])
def test_draft_authorship_is_immutable(owner, admin, team, col, val):
    """RC1: a draft edit can't rewrite who created it (or when) to dodge SELF_APPROVAL."""
    make_career(owner, team["fc_a"])
    owner.commit()
    value = team[val] if val else "2020-01-01T00:00:00Z"
    with pytest.raises(errors.CheckViolation, match="immutable"):
        admin.execute(f"UPDATE careers SET {col} = %s, updated_by = %s WHERE id = 'CA_TEST'",
                      (value, team["editor"]))


def test_draft_edit_requires_updated_by(owner, admin, team):
    make_career(owner, team["editor"])
    owner.commit()
    with pytest.raises(errors.NotNullViolation, match="updated_by is required"):
        admin.execute("UPDATE careers SET title = 'x', updated_by = NULL WHERE id = 'CA_TEST'")


def test_editors_cannot_be_set_by_the_caller(owner, admin, team):
    owner.execute(
        """INSERT INTO careers (id, title, main_area, what_the_work_is, created_by, updated_by, editors)
           VALUES ('CA_TEST', 'T', 'HLT', 'x', %s, %s, '{}')""", (team["fc_a"], team["fc_a"]))
    owner.commit()
    admin.execute("UPDATE careers SET editors = '{}', title = 'y', updated_by = %s WHERE id = 'CA_TEST'",
                  (team["editor"],))
    admin.commit()
    assert owner.execute("SELECT editors FROM careers WHERE id = 'CA_TEST'").fetchone()[0] == \
        [team["fc_a"], team["editor"]]
    with pytest.raises(errors.CheckViolation, match="may not change row content"):
        admin.execute("""UPDATE careers SET status = 'approved', approved_by = %s, editors = '{}'
                         WHERE id = 'CA_TEST'""", (team["fc_a"],))


@pytest.mark.parametrize("roles,active", [(["editor"], True), (["admin", "safety_reviewer"], True),
                                          (["fact_checker"], False)])
def test_approver_must_be_active_fact_checker(owner, admin, team, roles, active):
    other = make_admin(owner, "t_other", roles, active)
    make_career(owner, team["editor"])
    owner.commit()
    approve(admin, other, "careers", "CA_TEST", 1)
    with pytest.raises(errors.IntegrityConstraintViolation, match="not an active fact_checker"):
        admin.commit()


def test_source_must_be_opened(owner, admin, team):
    make_career(owner, team["editor"])
    owner.commit()
    admin.execute("""UPDATE careers SET status='approved', approved_by=%s, checked_on=current_date
                     WHERE id='CA_TEST'""", (team["fc_a"],))
    audit_approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    with pytest.raises(errors.IntegrityConstraintViolation, match="source not opened"):
        admin.commit()


def test_approval_cannot_change_content(owner, admin, team):
    make_career(owner, team["editor"])
    owner.commit()
    with pytest.raises(errors.CheckViolation, match="may not change row content"):
        admin.execute("""UPDATE careers SET status='approved', approved_by=%s, title='Sneaky'
                         WHERE id='CA_TEST'""", (team["fc_a"],))


def test_valid_approval_publishes_bumps_snapshot_and_supersedes(owner, admin, student, team):
    make_career(owner, team["editor"], title="First")
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    admin.commit()

    assert student.execute("SELECT title, version FROM kb_live_careers").fetchall() == [("First", 1)]
    assert student.execute("SELECT kb_current_snapshot()").fetchone()[0] == 1

    # An edit is a new draft version; v1 stays live until v2 is approved.
    admin.execute("""INSERT INTO careers (id, version, title, main_area, what_the_work_is, created_by, updated_by,
                                          tie_priority, second_area)
                     VALUES ('CA_TEST', 2, 'Second', 'HLT', 'Test work.', %s, %s, 1, 'PPL')""",
                  (team["editor"], team["editor"]))
    admin.commit()
    student.rollback()
    assert student.execute("SELECT title FROM kb_live_careers").fetchall() == [("First",)]

    approve(admin, team["fc_b"], "careers", "CA_TEST", 2)
    admin.commit()
    student.rollback()
    assert student.execute("SELECT title, version FROM kb_live_careers").fetchall() == [("Second", 2)]
    rows = owner.execute("""SELECT version, status, kb_version_from, kb_version_to
                            FROM careers WHERE id='CA_TEST' ORDER BY version""").fetchall()
    assert rows == [(1, "superseded", 1, 2), (2, "approved", 2, None)]


def test_approved_and_superseded_rows_are_immutable(owner, admin, team):
    make_career(owner, team["editor"])
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    admin.commit()
    with pytest.raises(errors.CheckViolation):
        owner.execute("UPDATE careers SET title = 'Changed' WHERE id = 'CA_TEST'")
    owner.rollback()
    with pytest.raises(errors.CheckViolation):
        owner.execute("UPDATE careers SET status = 'draft' WHERE id = 'CA_TEST'")
    owner.rollback()
    with pytest.raises(errors.CheckViolation, match="only draft KB rows can be deleted"):
        owner.execute("DELETE FROM careers WHERE id = 'CA_TEST'")
    owner.rollback()
    with pytest.raises(errors.InsufficientPrivilege):
        admin.execute("DELETE FROM careers WHERE id = 'CA_TEST'")


def test_reject_keeps_row_out_of_live_view(owner, admin, student, team):
    make_career(owner, team["editor"])
    owner.commit()
    admin.execute("UPDATE careers SET status='rejected', rejected_reason='wrong source' WHERE id='CA_TEST'")
    admin.commit()
    assert student.execute("SELECT count(*) FROM kb_live_careers").fetchone()[0] == 0


def test_live_view_filters_by_release(owner, admin, student, team):
    make_career(owner, team["editor"], cid="CA_R1", release="R1")
    make_career(owner, team["editor"], cid="CA_R2", release="R2", tie_priority=2)
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_R1", 1)
    approve(admin, team["fc_a"], "careers", "CA_R2", 1)
    admin.commit()
    assert [r[0] for r in student.execute("SELECT id FROM kb_live_careers ORDER BY id")] == ["CA_R1"]
    student.execute("SET app.release = 'R2'")
    assert [r[0] for r in student.execute("SELECT id FROM kb_live_careers ORDER BY id")] == ["CA_R1", "CA_R2"]


def test_live_view_hides_governance_columns(student):
    cols = {r[0] for r in student.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'kb_live_careers'")}
    assert {"id", "version", "release", "title", "kb_version_from"} <= cols
    assert not cols & {"status", "created_by", "updated_by", "editors", "approved_by", "checked_by", "ai_drafted"}


def test_approval_trigger_present_on_every_kb_table(owner):
    rows = owner.execute("""
        SELECT c.relname, t.tgdeferrable, t.tginitdeferred
          FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
         WHERE t.tgname LIKE '%_approval_check' AND t.tgconstraint <> 0""").fetchall()
    assert {r[0] for r in rows} == set(kb_tables(owner))
    assert all(r[1] and r[2] for r in rows)   # DEFERRABLE INITIALLY DEFERRED
