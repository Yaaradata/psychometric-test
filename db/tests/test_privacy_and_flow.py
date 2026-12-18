"""No personal data, distress_flag isolation, session rules, quiz scoring, migrations."""
import pytest
from psycopg import errors

from conftest import alembic

# Personal-data column names that must not exist anywhere (DP-1, Q&A rev 4, ADR-0009).
# Matched per underscore-separated token, so 'stage' or 'language' don't trip 'age'.
FORBIDDEN_TOKENS = {"gender", "sex", "caste", "community", "religion", "income", "salary", "phone", "mobile",
                    "email", "address", "aadhaar", "birth", "dob", "age", "father", "mother", "parent",
                    "firstname", "lastname", "fullname", "ip"}
FORBIDDEN_NAMES = {"first_name", "last_name", "full_name", "student_name", "parent_name",
                   "resume_code", "session_token", "token", "ip_address", "client_ip"}


def is_forbidden(column: str) -> bool:
    return column in FORBIDDEN_NAMES or bool(set(column.split("_")) & FORBIDDEN_TOKENS)


STUDENT_SIDE_TABLES = {"session", "session_event", "turn", "slot_state", "confirmation_round", "profile",
                       "quiz_response", "interest_score", "pathway_result", "report", "rating", "ai_call",
                       "rate_limit", "security_event", "distress_flag", "unmatched_idea_log",
                       "missing_degree_log", "student_question_log"}


def test_no_personal_data_columns_anywhere(owner):
    cols = owner.execute("""SELECT table_name, column_name FROM information_schema.columns
                            WHERE table_schema = 'public'""").fetchall()
    bad = [(t, c) for t, c in cols if is_forbidden(c)]
    assert bad == []


def test_student_side_tables_have_no_name_columns(owner):
    cols = owner.execute("""SELECT table_name, column_name FROM information_schema.columns
                            WHERE table_schema = 'public'""").fetchall()
    bad = [(t, c) for t, c in cols if t in STUDENT_SIDE_TABLES and "name" in c]
    assert bad == []


def test_distress_flag_has_no_link_to_session(owner):
    cols = {r[0] for r in owner.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'distress_flag'")}
    assert cols == {"flag_id", "level", "source", "masked_excerpt", "stage", "question",
                    "created_on", "reviewed", "reviewed_on"}
    fks = owner.execute("""SELECT count(*) FROM pg_constraint
                           WHERE conrelid = 'distress_flag'::regclass AND contype = 'f'""").fetchone()[0]
    assert fks == 0
    types = dict(owner.execute("""SELECT column_name, data_type FROM information_schema.columns
                                  WHERE table_name = 'distress_flag'""").fetchall())
    assert types["created_on"] == "date"          # date only, no time of day


def test_review_logs_have_no_session_id(owner):
    for t in ("unmatched_idea_log", "missing_degree_log", "student_question_log", "security_event"):
        cols = {r[0] for r in owner.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (t,))}
        assert not any("session" in c for c in cols), t


def test_distress_excerpt_max_200(owner):
    with pytest.raises(errors.StringDataRightTruncation):
        owner.execute("INSERT INTO distress_flag (level, source, masked_excerpt) VALUES ('stress', 'ai', %s)",
                      ("x" * 201,))


def _session(conn) -> str:
    return conn.execute(
        "INSERT INTO session (resume_code_hash) VALUES (digest(gen_random_uuid()::text, 'sha256')) RETURNING id"
    ).fetchone()[0]


def test_session_expiry_slides_7_days_after_last_activity(owner):
    sid = _session(owner)
    assert owner.execute("SELECT expires_at - last_activity_at FROM session WHERE id = %s",
                         (sid,)).fetchone()[0].days == 7
    owner.execute("UPDATE session SET last_activity_at = now() + interval '3 days' WHERE id = %s", (sid,))
    delta = owner.execute("SELECT expires_at - now() FROM session WHERE id = %s", (sid,)).fetchone()[0]
    assert delta.days == 10


def test_session_hashes_only(owner):
    with pytest.raises(errors.CheckViolation):
        owner.execute("INSERT INTO session (resume_code_hash) VALUES ('ABC234'::bytea)")   # raw code refused


def test_idempotent_turns(owner):
    sid = _session(owner)
    owner.execute("INSERT INTO turn (session_id, client_seq, kind, response) VALUES (%s, 1, 'answer', '{}')", (sid,))
    with pytest.raises(errors.UniqueViolation):
        owner.execute("INSERT INTO turn (session_id, client_seq, kind, response) VALUES (%s, 1, 'answer', '{}')", (sid,))


@pytest.mark.parametrize("value,points,ok", [("love", 2, True), ("okay", 1, True), ("not_for_me", 0, True),
                                             ("never_tried", 0, True), ("love", 1, False), ("never_tried", 1, False),
                                             ("strong", 0, False)])
def test_activity_scoring_2_1_0_0(owner, value, points, ok):
    sid = _session(owner)
    stmt = """INSERT INTO quiz_response (session_id, item_id, item_version, kind, area, value, points, client_seq)
              VALUES (%s, 'II_1', 1, 'activity', 'HLT', %s, %s, 1)"""
    if ok:
        owner.execute(stmt, (sid, value, points))
    else:
        with pytest.raises(errors.CheckViolation):
            owner.execute(stmt, (sid, value, points))


def test_interest_score_and_report_flags(owner):
    sid = _session(owner)
    owner.execute("""INSERT INTO interest_score (session_id, area, raw_points, max_points, score, rank, worth_exploring)
                     VALUES (%s, 'NAT', 3, 8, 38, 4, true)""", (sid,))
    pr = owner.execute("""INSERT INTO pathway_result (session_id, kind, container, input_hash, output_hash,
                                                      kb_version, rules_version)
                          VALUES (%s, 'final', '{}', repeat('a', 64), repeat('b', 64), 0, 'rules@1') RETURNING id""",
                       (sid,)).fetchone()[0]
    owner.execute("""INSERT INTO report (session_id, pathway_result_id, source, test_version, parts)
                     VALUES (%s, %s, 'template', 'quiz@1+kb@0+rules@1+prompts@1', '[]')""", (sid, pr))
    assert owner.execute("SELECT template_fallback FROM report").fetchone()[0] is True
    for kind, value in (("clarity_before", 2), ("clarity_after", 4), ("sounds_like_you", 5)):
        owner.execute("INSERT INTO rating (session_id, kind, value) VALUES (%s, %s, %s)", (sid, kind, value))
    with pytest.raises(errors.CheckViolation):
        owner.execute("INSERT INTO rating (session_id, kind, value) VALUES (%s, 'clarity_before', 6) "
                      "ON CONFLICT (session_id, kind) DO UPDATE SET value = excluded.value", (sid,))


def test_pure_science_is_a_12th_group(owner):
    assert owner.execute("SELECT name FROM twelfth_group WHERE code = 'pure_sci_bio'").fetchone()
    assert owner.execute("SELECT valid_group_codes(ARRAY['pure_sci_bio','maths_cs'])").fetchone()[0]
    assert not owner.execute("SELECT valid_group_codes(ARRAY['PURE_SCI_BIO'])").fetchone()[0]


def test_migrations_down_and_up_again(empty_db_url):
    assert alembic(empty_db_url, "upgrade", "head").returncode == 0
    res = alembic(empty_db_url, "downgrade", "base")
    assert res.returncode == 0, res.stderr[-3000:]
    import psycopg
    with psycopg.connect(empty_db_url) as c:
        left = c.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                            WHERE n.nspname = 'public' AND c.relkind IN ('r','v')
                              AND c.relname <> 'alembic_version'""").fetchone()[0]
    assert left == 0
    res = alembic(empty_db_url, "upgrade", "head")
    assert res.returncode == 0, res.stderr[-3000:]
