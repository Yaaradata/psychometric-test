"""Migration 0010: KB columns and the glossary table for content/wave1 data the tables could not
hold (ADR-0013, YAA-104)."""
import psycopg
import pytest
from psycopg import errors

from conftest import alembic, approve, make_admin

SRC = "https://example.org/src"


def exam(conn, author, eid="EX_TEST", version=1, **cols):
    cols = {"name": "Test exam", **cols}
    names = ", ".join(cols)
    marks = ", ".join(["%s"] * len(cols))
    conn.execute(
        f"""INSERT INTO entrance_exams (id, version, source_url, created_by, updated_by, {names})
            VALUES (%s, %s, %s, %s, %s, {marks})""",
        (eid, version, SRC, author, author, *cols.values()))


def worry(conn, author, wid="WL_MARKS", version=1, **cols):
    cols = {"worry_code": "marks", "label": "Marks", "text": "Marks never close every door.",
            "action": "Ask a teacher which topic would help most.", **cols}
    names = ", ".join(cols)
    marks = ", ".join(["%s"] * len(cols))
    conn.execute(
        f"""INSERT INTO worry_lines (id, version, source_url, created_by, updated_by, {names})
            VALUES (%s, %s, %s, %s, %s, {marks})""",
        (wid, version, SRC, author, author, *cols.values()))


def course(conn, author, cid="CO_TEST", groups=(), needs_degree_first=False):
    conn.execute(
        """INSERT INTO courses (id, name, level, eligible_12th_groups, needs_degree_first,
                                source_url, created_by, updated_by)
           VALUES (%s, 'Test course', 'PG degree', %s, %s, %s, %s, %s)""",
        (cid, list(groups), needs_degree_first, SRC, author, author))


def glossary(conn, author, gid="GL_ITI", version=1, term="ITI", answer="ITI means Industrial Training Institute."):
    conn.execute(
        """INSERT INTO glossary (id, version, term, student_answer, source_url, created_by, updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (gid, version, term, answer, SRC, author, author))


# --- 1. entrance_exams --------------------------------------------------------------------

def test_exam_defaults_to_kind_exam_with_competition_not_set(owner, team):
    exam(owner, team["editor"])
    owner.commit()
    assert owner.execute(
        "SELECT kind, high_competition, student_answer FROM entrance_exams WHERE id = 'EX_TEST'"
    ).fetchone() == ("exam", None, None)


def test_marks_based_admission_with_answer_is_stored(owner, team):
    exam(owner, team["editor"], kind="marks_based", high_competition=False,
         student_answer="TNEA is online counselling for engineering seats. There is no entrance exam.")
    owner.commit()
    assert owner.execute("SELECT kind, high_competition FROM entrance_exams").fetchone() == ("marks_based", False)


@pytest.mark.parametrize("cols", [{"kind": "interview"}, {"kind": ""}, {"student_answer": ""},
                                  {"student_answer": "x" * 401}])
def test_bad_exam_values_are_refused(owner, team, cols):
    with pytest.raises(errors.CheckViolation):
        exam(owner, team["editor"], **cols)


# --- 2. worry_lines -----------------------------------------------------------------------

@pytest.mark.parametrize("code", ["marks", "money_fees", "family_expectations", "dont_know_options",
                                  "competition", "near_home", "other"])
def test_all_seven_sheet_worry_codes_are_accepted(owner, team, code):
    worry(owner, team["editor"], wid=f"WL_{code.upper()}", worry_code=code)
    owner.commit()


def test_concern_lines_still_work_as_before(owner, team):
    owner.execute(
        """INSERT INTO worry_lines (id, concern_code, text, source_url, created_by, updated_by)
           VALUES ('WL_C', 'long_study', 'This route takes many years.', %s, %s, %s)""",
        (SRC, team["editor"], team["editor"]))
    owner.commit()


@pytest.mark.parametrize("cols,constraint", [
    ({"worry_code": "fees"}, "worry_lines_worry_code_valid"),
    ({"concern_code": "long_study"}, "worry_lines_one_code"),                # both codes
    ({"worry_code": None}, "worry_lines_one_code"),                          # neither code
    ({"label": None}, "worry_lines_worry_fields"),
    ({"action": None}, "worry_lines_worry_fields"),
    ({"label": "x" * 61}, "worry_lines_label_len"),
    ({"action": "x" * 301}, "worry_lines_action_len"),
])
def test_bad_worry_lines_are_refused(owner, team, cols, constraint):
    with pytest.raises(errors.CheckViolation, match=constraint):
        worry(owner, team["editor"], **cols)


def test_two_live_lines_for_one_worry_code_fail_at_commit(owner, admin, team):
    worry(owner, team["editor"], wid="WL_A")
    worry(owner, team["editor"], wid="WL_B")
    owner.commit()
    approve(admin, team["fc_a"], "worry_lines", "WL_A", 1)
    approve(admin, team["fc_a"], "worry_lines", "WL_B", 1)
    with pytest.raises(errors.ExclusionViolation, match="worry_lines_worry_code_unique_live"):
        admin.commit()


def test_new_version_of_a_worry_line_replaces_the_old_one(owner, admin, team):
    worry(owner, team["editor"])
    owner.commit()
    approve(admin, team["fc_a"], "worry_lines", "WL_MARKS", 1)
    admin.commit()
    worry(owner, team["editor"], version=2, text="Marks matter, but not for every route.")
    owner.commit()
    approve(admin, team["fc_a"], "worry_lines", "WL_MARKS", 2)
    admin.commit()
    assert owner.execute("SELECT version, status FROM worry_lines ORDER BY version").fetchall() == \
        [(1, "superseded"), (2, "approved")]


# --- 3. banned_phrases --------------------------------------------------------------------

def test_banned_phrase_reason_is_stored_and_bounded(owner, team):
    ins = """INSERT INTO banned_phrases (id, phrase, reason, created_by, updated_by)
             VALUES (%s, 'guaranteed', %s, %s, %s)"""
    owner.execute(ins, ("BP_1", "No outcome is guaranteed", team["editor"], team["editor"]))
    owner.commit()
    with pytest.raises(errors.CheckViolation, match="banned_phrases_reason_len"):
        owner.execute(ins, ("BP_2", "x" * 301, team["editor"], team["editor"]))


# --- 4. courses ---------------------------------------------------------------------------

def test_degree_first_course_has_no_12th_groups(owner, team):
    course(owner, team["editor"], needs_degree_first=True)
    owner.commit()
    assert owner.execute("SELECT needs_degree_first, eligible_12th_groups FROM courses").fetchone() == (True, [])


def test_degree_first_course_with_12th_groups_is_refused(owner, team):
    group = owner.execute("SELECT code FROM twelfth_group ORDER BY code LIMIT 1").fetchone()[0]
    with pytest.raises(errors.CheckViolation, match="courses_degree_first_no_groups"):
        course(owner, team["editor"], groups=[group], needs_degree_first=True)


def test_ordinary_course_defaults_to_not_degree_first(owner, team):
    group = owner.execute("SELECT code FROM twelfth_group ORDER BY code LIMIT 1").fetchone()[0]
    course(owner, team["editor"], groups=[group])
    owner.commit()
    assert owner.execute("SELECT needs_degree_first FROM courses").fetchone() == (False,)


# --- 5. glossary --------------------------------------------------------------------------

def test_glossary_has_the_kb_governance_columns_and_constraints(owner):
    def cols(t):
        return {r[0]: r[1:] for r in owner.execute(
            """SELECT column_name, data_type, is_nullable, column_default
                 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s""", (t,))}
    glossary_cols, exam_cols = cols("glossary"), cols("entrance_exams")
    governance = set(cols("distress_terms")) - {"term", "level", "language", "match_type"}
    assert set(glossary_cols) == governance | {"term", "student_answer"}
    for c in governance:
        assert glossary_cols[c] == exam_cols[c], c
    named = {r[0] for r in owner.execute(
        "SELECT conname FROM pg_constraint WHERE conrelid = 'glossary'::regclass")}
    assert {"kb_approved_fields", "kb_superseded_fields", "kb_draft_fields", "glossary_pkey",
            "glossary_created_by_fk", "glossary_approved_by_fk", "glossary_term_unique_live"} <= named


def test_glossary_rows_are_drafts_and_need_the_full_approval(owner, admin, team):
    with pytest.raises(errors.CheckViolation, match="inserted as draft"):
        owner.execute(
            """INSERT INTO glossary (id, term, student_answer, status, created_by, updated_by)
               VALUES ('GL_X', 'X', 'x', 'approved', %s, %s)""", (team["editor"], team["editor"]))
    owner.rollback()
    glossary(owner, team["editor"])
    owner.commit()
    approve(admin, team["fc_a"], "glossary", "GL_ITI", 1, with_audit=False)
    with pytest.raises(errors.IntegrityConstraintViolation, match="no kb_approve audit row"):
        admin.commit()
    admin.rollback()
    approve(admin, team["editor"], "glossary", "GL_ITI", 1)
    with pytest.raises(errors.IntegrityConstraintViolation):
        admin.commit()                                   # editor is not a fact checker
    admin.rollback()
    approve(admin, team["fc_a"], "glossary", "GL_ITI", 1)
    admin.commit()


def test_glossary_content_is_frozen_after_approval(owner, admin, team):
    glossary(owner, team["editor"])
    owner.commit()
    approve(admin, team["fc_a"], "glossary", "GL_ITI", 1)
    admin.commit()
    with pytest.raises(errors.CheckViolation, match="not allowed"):
        admin.execute("UPDATE glossary SET student_answer = 'changed', updated_by = %s WHERE id = 'GL_ITI'",
                      (team["editor"],))


def test_two_live_glossary_entries_for_one_term_fail_at_commit(owner, admin, team):
    glossary(owner, team["editor"], gid="GL_A", term="ITI")
    glossary(owner, team["editor"], gid="GL_B", term="iti")
    owner.commit()
    approve(admin, team["fc_a"], "glossary", "GL_A", 1)
    approve(admin, team["fc_a"], "glossary", "GL_B", 1)
    with pytest.raises(errors.ExclusionViolation, match="glossary_term_unique_live"):
        admin.commit()


@pytest.mark.parametrize("term,answer", [("", "x"), ("x" * 81, "x"), ("ITI", ""), ("ITI", "x" * 401)])
def test_bad_glossary_values_are_refused(owner, team, term, answer):
    with pytest.raises(errors.CheckViolation):
        glossary(owner, team["editor"], term=term, answer=answer)


def test_admin_can_write_glossary_drafts_student_cannot(admin, student, team):
    glossary(admin, team["editor"])
    admin.commit()
    with pytest.raises(errors.InsufficientPrivilege):
        student.execute("SELECT * FROM glossary")


# --- live views and grants ----------------------------------------------------------------

def test_students_see_new_columns_and_approved_glossary_through_live_views(owner, admin, student, team):
    exam(owner, team["editor"], kind="marks_based", high_competition=False, student_answer="Uses 12th marks.")
    worry(owner, team["editor"])
    course(owner, team["editor"], needs_degree_first=True)
    owner.execute("""INSERT INTO banned_phrases (id, phrase, reason, created_by, updated_by)
                     VALUES ('BP_1', 'guaranteed', 'No outcome is guaranteed', %s, %s)""",
                  (team["editor"], team["editor"]))
    glossary(owner, team["editor"])
    owner.commit()
    for table, rid in [("entrance_exams", "EX_TEST"), ("worry_lines", "WL_MARKS"), ("courses", "CO_TEST"),
                       ("banned_phrases", "BP_1"), ("glossary", "GL_ITI")]:
        approve(admin, team["fc_a"], table, rid, 1)
    admin.commit()

    assert student.execute(
        "SELECT kind, high_competition, student_answer FROM kb_live_entrance_exams").fetchone() == \
        ("marks_based", False, "Uses 12th marks.")
    assert student.execute(
        "SELECT worry_code, label, action, concern_code FROM kb_live_worry_lines").fetchone() == \
        ("marks", "Marks", "Ask a teacher which topic would help most.", None)
    assert student.execute("SELECT needs_degree_first FROM kb_live_courses").fetchone() == (True,)
    assert student.execute("SELECT reason FROM kb_live_banned_phrases").fetchone() == ("No outcome is guaranteed",)
    assert student.execute("SELECT term, student_answer FROM kb_live_glossary").fetchone() == \
        ("ITI", "ITI means Industrial Training Institute.")
    # Governance columns stay hidden, as in every kb_live_ view.
    cols = [d.name for d in student.execute("SELECT * FROM kb_live_glossary LIMIT 0").description]
    assert "approved_by" not in cols and "editors" not in cols and "kb_version_from" in cols


def test_drafts_are_not_in_the_live_views(owner, student, team):
    glossary(owner, team["editor"])
    exam(owner, team["editor"])
    owner.commit()
    assert student.execute("SELECT count(*) FROM kb_live_glossary").fetchone() == (0,)
    assert student.execute("SELECT count(*) FROM kb_live_entrance_exams").fetchone() == (0,)


def test_helper_is_not_callable_by_runtime_roles(admin):
    with pytest.raises(errors.InsufficientPrivilege):
        admin.execute("SELECT kb_rebuild_live_view('glossary')")


# --- up / down ----------------------------------------------------------------------------

def _shape(url):
    with psycopg.connect(url) as c:
        cols = c.execute(
            """SELECT table_name, column_name, is_nullable FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name IN ('entrance_exams','worry_lines','banned_phrases','courses','glossary',
                                     'kb_live_entrance_exams','kb_live_worry_lines','kb_live_banned_phrases',
                                     'kb_live_courses','kb_live_glossary')
                ORDER BY 1, 2""").fetchall()
        tables = [r[0] for r in c.execute("SELECT table_name FROM kb_tables ORDER BY 1")]
        grants = c.execute(
            """SELECT table_name, grantee, privilege_type FROM information_schema.role_table_grants
                WHERE grantee IN ('app_student','app_admin') AND table_name LIKE 'kb_live_%'
                ORDER BY 1, 2, 3""").fetchall()
        fn = c.execute("SELECT count(*) FROM pg_proc WHERE proname = 'kb_rebuild_live_view'").fetchone()[0]
    return cols, tables, grants, fn


def test_0010_down_restores_0009_and_up_again_is_identical(empty_db_url):
    assert alembic(empty_db_url, "upgrade", "0009").returncode == 0
    before = _shape(empty_db_url)
    assert alembic(empty_db_url, "upgrade", "head").returncode == 0
    after = _shape(empty_db_url)
    assert after != before and "glossary" in after[1] and after[3] == 1
    res = alembic(empty_db_url, "downgrade", "0009")
    assert res.returncode == 0, res.stderr[-3000:]
    assert _shape(empty_db_url) == before
    res = alembic(empty_db_url, "upgrade", "head")
    assert res.returncode == 0, res.stderr[-3000:]
    assert _shape(empty_db_url) == after


def test_0010_down_is_refused_while_worry_lines_exist(empty_db_url):
    assert alembic(empty_db_url, "upgrade", "head").returncode == 0
    with psycopg.connect(empty_db_url) as c:
        uid = make_admin(c, "t_ed", ["editor"])
        worry(c, uid)
        c.commit()
    res = alembic(empty_db_url, "downgrade", "0009")
    assert res.returncode != 0
    assert "worry_code" in res.stderr
    with psycopg.connect(empty_db_url) as c:        # nothing was changed
        assert c.execute("SELECT count(*) FROM worry_lines WHERE worry_code = 'marks'").fetchone() == (1,)
