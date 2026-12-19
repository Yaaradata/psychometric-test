"""Migration 0007: careers.subjects_used and careers.tie_priority (tie rule changed 19 Dec 2026,
decided by Usha; YAA-41). tie_priority is required and unique among live (approved) careers."""
import psycopg
import pytest
from psycopg import errors

from conftest import approve, make_career


def publish(owner, admin, team, cid: str, tie_priority, **kw) -> None:
    make_career(owner, team["editor"], cid=cid, tie_priority=tie_priority, **kw)
    owner.commit()
    approve(admin, team["fc_a"], "careers", cid, kw.get("version", 1))
    admin.commit()


def test_approval_without_tie_priority_fails(owner, admin, team):
    make_career(owner, team["editor"], tie_priority=None)        # a draft may leave it empty
    owner.commit()
    with pytest.raises(errors.CheckViolation, match="careers_tie_priority_live"):
        approve(admin, team["fc_a"], "careers", "CA_TEST", 1)


def test_repeated_tie_priority_among_live_careers_fails_at_commit(owner, admin, team):
    publish(owner, admin, team, "CA_A", 5)
    make_career(owner, team["editor"], cid="CA_B", tie_priority=5)   # drafts may repeat it
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_B", 1)               # deferred: checked at COMMIT
    with pytest.raises(errors.ExclusionViolation, match="careers_tie_priority_unique_live"):
        admin.commit()


def test_live_careers_can_swap_numbers_in_one_batch(owner, admin, team):
    publish(owner, admin, team, "CA_A", 1)
    publish(owner, admin, team, "CA_B", 2)
    make_career(owner, team["editor"], cid="CA_A", version=2, tie_priority=2)
    make_career(owner, team["editor"], cid="CA_B", version=2, tie_priority=1)
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_A", 2)
    approve(admin, team["fc_a"], "careers", "CA_B", 2)
    admin.commit()
    rows = owner.execute("""SELECT id, tie_priority FROM careers WHERE status = 'approved'
                            ORDER BY tie_priority""").fetchall()
    assert rows == [("CA_B", 1), ("CA_A", 2)]


def test_new_version_may_keep_its_number_and_superseded_rows_are_not_checked(owner, admin, team):
    publish(owner, admin, team, "CA_A", 7)
    make_career(owner, team["editor"], cid="CA_A", version=2, tie_priority=7)
    owner.commit()
    approve(admin, team["fc_b"], "careers", "CA_A", 2)
    admin.commit()
    publish(owner, admin, team, "CA_B", 8)
    assert owner.execute("""SELECT version, status, tie_priority FROM careers WHERE id = 'CA_A'
                            ORDER BY version""").fetchall() == [(1, "superseded", 7), (2, "approved", 7)]


def test_r1_and_r2_live_careers_share_one_numbering(owner, admin, team):
    publish(owner, admin, team, "CA_R1", 3, release="R1")
    make_career(owner, team["editor"], cid="CA_R2", release="R2", tie_priority=3)
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_R2", 1)
    with pytest.raises(errors.ExclusionViolation):
        admin.commit()


def test_tie_priority_and_subjects_used_are_frozen_after_approval(owner, admin, team):
    publish(owner, admin, team, "CA_A", 4, subjects_used=["Biology"])
    for col, val in (("tie_priority", 9), ("subjects_used", ["Physics"])):
        with pytest.raises(errors.CheckViolation):
            admin.execute(f"UPDATE careers SET {col} = %s WHERE id = 'CA_A'", (val,))
        admin.rollback()


@pytest.mark.parametrize("bad", [0, -1])
def test_tie_priority_must_be_positive(owner, team, bad):
    with pytest.raises(errors.CheckViolation, match="careers_tie_priority_positive"):
        make_career(owner, team["editor"], tie_priority=bad)


@pytest.mark.parametrize("bad", [["Biology", None], ["Biology", ""]])
def test_subjects_used_has_no_blank_entries(owner, team, bad):
    with pytest.raises(errors.CheckViolation, match="careers_subjects_used_clean"):
        make_career(owner, team["editor"], subjects_used=bad)


def test_students_see_the_new_columns_in_the_live_view(owner, admin, student, team):
    publish(owner, admin, team, "CA_A", 4, subjects_used=["Biology", "Chemistry"])
    assert student.execute("SELECT subjects_used, tie_priority FROM kb_live_careers").fetchall() == \
        [(["Biology", "Chemistry"], 4)]


def test_validated_on_a_fresh_database(owner):
    assert owner.execute("""SELECT convalidated FROM pg_constraint
                            WHERE conname = 'careers_tie_priority_live'""").fetchone()[0] is True
