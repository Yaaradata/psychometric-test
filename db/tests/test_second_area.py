"""Migration 0008: an approved career must have a second area (ADR-0004 update; YAA-53).
Drafts may leave it empty while being edited."""
import pytest
from psycopg import errors

from conftest import alembic, approve, make_career


def test_approving_a_draft_without_second_area_fails(owner, admin, team):
    make_career(owner, team["editor"], second_area=None)
    owner.commit()
    with pytest.raises(errors.CheckViolation, match="careers_second_area_live"):
        approve(admin, team["fc_a"], "careers", "CA_TEST", 1)


def test_approving_a_draft_with_blank_second_area_fails(owner, admin, team):
    make_career(owner, team["editor"], second_area="")
    owner.commit()
    with pytest.raises((errors.CheckViolation, errors.ForeignKeyViolation)):
        approve(admin, team["fc_a"], "careers", "CA_TEST", 1)


def test_approving_a_draft_with_second_area_works(owner, admin, team):
    make_career(owner, team["editor"], second_area="PPL")
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1)
    admin.commit()
    assert owner.execute("SELECT status, second_area FROM careers WHERE id = 'CA_TEST'").fetchone() == \
        ("approved", "PPL")


def test_a_draft_without_second_area_can_be_saved_and_edited(owner, admin, team):
    make_career(owner, team["editor"], second_area=None)
    owner.commit()
    admin.execute("UPDATE careers SET title = 'Edited', updated_by = %s WHERE id = 'CA_TEST'", (team["editor"],))
    admin.commit()
    assert owner.execute("SELECT title, second_area FROM careers WHERE id = 'CA_TEST'").fetchone() == \
        ("Edited", None)


def test_0008_down_then_up_is_clean(empty_db_url):
    assert alembic(empty_db_url, "upgrade", "head").returncode == 0
    res = alembic(empty_db_url, "downgrade", "0007")
    assert res.returncode == 0, res.stderr[-3000:]
    import psycopg
    with psycopg.connect(empty_db_url) as c:
        assert c.execute("SELECT count(*) FROM pg_constraint WHERE conname = 'careers_second_area_live'").fetchone()[0] == 0
    res = alembic(empty_db_url, "upgrade", "head")
    assert res.returncode == 0, res.stderr[-3000:]
    with psycopg.connect(empty_db_url) as c:
        assert c.execute("SELECT count(*) FROM pg_constraint WHERE conname = 'careers_second_area_live'").fetchone()[0] == 1
