"""Least-privilege roles (C1) and the append-only audit log (ADR-0008)."""
import psycopg
import pytest
from psycopg import errors

from conftest import make_admin

# The complete table-level privilege set for each runtime role. Any drift (a new grant
# or a missing one) fails test_grants_are_exactly_as_specified.
STUDENT = {
    "session": {"SELECT", "INSERT", "UPDATE"},
    "session_event": {"INSERT"},
    "turn": {"SELECT", "INSERT"},
    "slot_state": {"SELECT", "INSERT", "UPDATE"},
    "confirmation_round": {"SELECT", "INSERT", "UPDATE"},
    "profile": {"SELECT", "INSERT", "UPDATE"},
    "quiz_response": {"SELECT", "INSERT", "UPDATE"},
    "interest_score": {"SELECT", "INSERT", "UPDATE"},
    "pathway_result": {"SELECT", "INSERT"},
    "report": {"SELECT", "INSERT"},
    "rating": {"SELECT", "INSERT", "UPDATE"},
    "ai_call": {"INSERT"},
    "rate_limit": {"SELECT", "INSERT", "UPDATE"},
    "security_event": {"INSERT"},
    "distress_flag": {"INSERT"},
    "unmatched_idea_log": {"INSERT"},
    "missing_degree_log": {"INSERT"},
    "student_question_log": {"INSERT"},
    "interest_area": {"SELECT"},
    "twelfth_group": {"SELECT"},
    "app_config": {"SELECT"},
}
STUDENT_COLUMN_UPDATES = {("report", "nudge")}

ADMIN = {
    "admin_user": {"SELECT", "INSERT", "UPDATE"},
    "admin_session": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "admin_setup_token": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "app_config": {"SELECT", "UPDATE"},
    "audit_log": {"SELECT", "INSERT"},
    "distress_flag": {"SELECT", "DELETE"},
    "rate_limit": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "security_event": {"SELECT", "INSERT", "DELETE"},
    "unmatched_idea_log": {"SELECT"},
    "missing_degree_log": {"SELECT"},
    "student_question_log": {"SELECT"},
    "determinism_replay": {"INSERT"},   # 0014: the nightly replay writes its result
    "kb_tables": {"SELECT"},
    "kb_snapshot": {"SELECT"},
    "interest_area": {"SELECT"},
    "twelfth_group": {"SELECT"},
}
# 0009: the metric views are readable by app_admin only (YAA-92).
METRIC_VIEWS = {"v_metric_completion", "v_metric_time_taken", "v_metric_ai_pass_rate", "v_metric_determinism",
                "v_metric_fallback_mix", "v_metric_fallback_sessions", "v_metric_ai_calls_per_student",
                "v_metric_ai_cap", "v_metric_ai_hourly", "v_metric_ai_breaker", "v_metric_ratings",
                "v_metric_unmatched_ideas", "v_metric_missing_degrees", "v_metric_security_events"}
# RC3: app_admin reads ai_call through a column list only (no table-level SELECT).
ADMIN_AI_CALL_COLUMNS = {
    "id", "job", "slot", "attempt", "model_requested", "model_used", "provider_used", "prompt_version",
    "prompt_sha", "masker_version", "input_sha", "status", "http_status", "error_code",
    "validation_errors", "latency_ms", "tokens_in", "tokens_out", "cost_usd", "fallback", "created_at",
    "text_purged_at",   # 0014: stamp set by the purge job
}
ADMIN_COLUMN_UPDATES = {("ai_call", "input_masked"), ("ai_call", "output"), ("ai_call", "text_purged_at"),
                        ("distress_flag", "reviewed"), ("distress_flag", "reviewed_on")}


def table_grants(conn, role: str) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for table, priv in conn.execute(
            """SELECT table_name, privilege_type FROM information_schema.role_table_grants
                WHERE grantee = %s AND table_schema = 'public'""", (role,)):
        out.setdefault(table, set()).add(priv)
    return out


def column_only_updates(conn, role: str) -> set[tuple[str, str]]:
    """Column-level UPDATE grants that are not implied by a table-level UPDATE."""
    rows = conn.execute(
        """SELECT cp.table_name, cp.column_name FROM information_schema.column_privileges cp
            WHERE cp.grantee = %s AND cp.table_schema = 'public' AND cp.privilege_type = 'UPDATE'
              AND NOT EXISTS (SELECT 1 FROM information_schema.role_table_grants tg
                               WHERE tg.grantee = cp.grantee AND tg.table_name = cp.table_name
                                 AND tg.privilege_type = 'UPDATE')""", (role,)).fetchall()
    return {(t, c) for t, c in rows}


def column_only_privs(conn, role: str, priv: str) -> set[tuple[str, str]]:
    """Column-level grants of `priv` that are not implied by a table-level grant."""
    rows = conn.execute(
        """SELECT cp.table_name, cp.column_name FROM information_schema.column_privileges cp
            WHERE cp.grantee = %s AND cp.table_schema = 'public' AND cp.privilege_type = %s
              AND NOT EXISTS (SELECT 1 FROM information_schema.role_table_grants tg
                               WHERE tg.grantee = cp.grantee AND tg.table_name = cp.table_name
                                 AND tg.privilege_type = %s)""", (role, priv, priv)).fetchall()
    return {(t, c) for t, c in rows}


def test_grants_are_exactly_as_specified(owner):
    kb = [r[0] for r in owner.execute("SELECT table_name FROM kb_tables")]
    student_expected = dict(STUDENT, **{f"kb_live_{t}": {"SELECT"} for t in kb})
    admin_expected = dict(ADMIN, **{t: {"SELECT", "INSERT", "UPDATE"} for t in kb},
                          **{f"kb_live_{t}": {"SELECT"} for t in kb},
                          **{v: {"SELECT"} for v in METRIC_VIEWS})
    assert table_grants(owner, "app_student") == student_expected
    assert table_grants(owner, "app_admin") == admin_expected
    assert column_only_updates(owner, "app_student") == STUDENT_COLUMN_UPDATES
    assert column_only_updates(owner, "app_admin") == ADMIN_COLUMN_UPDATES
    assert column_only_privs(owner, "app_student", "SELECT") == set()
    assert column_only_privs(owner, "app_admin", "SELECT") == {("ai_call", c) for c in ADMIN_AI_CALL_COLUMNS}


def test_app_admin_cannot_link_ai_call_to_a_session(owner, admin):
    """RC3 (C10/I6): no session_id, trace_ref or masked text for app_admin."""
    for col in ["session_id", "trace_ref", "input_masked", "output"]:
        with pytest.raises(errors.InsufficientPrivilege):
            admin.execute(f"SELECT {col} FROM ai_call")
        admin.rollback()
    with pytest.raises(errors.InsufficientPrivilege):
        admin.execute("SELECT * FROM ai_call")
    admin.rollback()
    admin.execute("SELECT count(*), sum(tokens_in) FROM ai_call WHERE created_at > now() - interval '1 hour'")
    all_cols = {r[0] for r in owner.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'ai_call'")}
    assert all_cols - ADMIN_AI_CALL_COLUMNS == {"session_id", "trace_ref", "input_masked", "output"}


def test_app_student_cannot_read_any_base_kb_table(db_url, owner):
    kb = [r[0] for r in owner.execute("SELECT table_name FROM kb_tables ORDER BY 1")]
    for t in kb:
        with psycopg.connect(db_url) as c:
            c.execute("SET ROLE app_student")
            with pytest.raises(errors.InsufficientPrivilege):
                c.execute(f"SELECT 1 FROM {t} LIMIT 1")
            c.rollback()
            c.execute("SET ROLE app_student")
            c.execute(f"SELECT 1 FROM kb_live_{t} LIMIT 1")   # the view works


@pytest.mark.parametrize("table", ["admin_user", "admin_session", "audit_log", "kb_snapshot",
                                   "distress_flag", "ai_call", "security_event", "unmatched_idea_log"])
def test_app_student_cannot_read_admin_and_log_tables(student, table):
    with pytest.raises(errors.InsufficientPrivilege):
        student.execute(f"SELECT 1 FROM {table} LIMIT 1")


@pytest.mark.parametrize("table", ["session", "turn", "profile", "report", "slot_state", "quiz_response"])
def test_app_admin_cannot_read_student_sessions(admin, table):
    with pytest.raises(errors.InsufficientPrivilege):
        admin.execute(f"SELECT 1 FROM {table} LIMIT 1")


@pytest.mark.parametrize("stmt", [
    "UPDATE audit_log SET actor = 'x'",
    "DELETE FROM audit_log",
    "TRUNCATE audit_log",
])
def test_app_admin_cannot_update_delete_or_truncate_audit_log(owner, admin, stmt):
    owner.execute("INSERT INTO audit_log (actor, action) VALUES ('system', 'purge_run')")
    owner.commit()
    with pytest.raises(errors.InsufficientPrivilege):
        admin.execute(stmt)


def test_app_admin_can_append_and_read_audit_log(admin):
    admin.execute("INSERT INTO audit_log (actor, action, detail) VALUES ('system', 'purge_run', '{\"n\":1}')")
    admin.commit()
    assert admin.execute("SELECT count(*) FROM audit_log").fetchone()[0] == 1


@pytest.mark.parametrize("stmt", ["UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"])
def test_audit_log_is_append_only_even_for_owner(owner, stmt):
    owner.execute("INSERT INTO audit_log (actor, action) VALUES ('system', 'purge_run')")
    owner.commit()
    with pytest.raises(errors.InsufficientPrivilege, match="append-only"):
        owner.execute(stmt)


def test_audit_log_at_and_txid_cannot_be_forged(owner, admin):
    """RC2: at and txid are stamped by the server whatever the caller sends."""
    real_txid = admin.execute("SELECT txid_current()").fetchone()[0]
    admin.execute("""INSERT INTO audit_log (at, txid, actor, action)
                     VALUES ('2000-01-01T00:00:00Z', 42, 'system', 'purge_run')""")
    at_ok, txid = admin.execute(
        "SELECT at > now() - interval '1 minute', txid FROM audit_log").fetchone()
    admin.commit()
    assert at_ok and txid == real_txid


def test_forged_txid_does_not_satisfy_approval_check(owner, admin, team):
    """RC2: an audit row written earlier with this transaction's txid forged does not count."""
    from conftest import approve, make_career
    make_career(owner, team["editor"])
    owner.commit()
    # The approving transaction starts; another connection writes an audit row claiming its txid.
    victim_txid = admin.execute("SELECT txid_current()").fetchone()[0]
    owner.execute("""INSERT INTO audit_log (txid, actor_admin_id, actor, action, target_table, target_id, target_version)
                     VALUES (%s, %s, 't', 'kb_approve', 'careers', 'CA_TEST', 1)""", (victim_txid, team["fc_a"]))
    owner.commit()
    approve(admin, team["fc_a"], "careers", "CA_TEST", 1, with_audit=False)
    with pytest.raises(errors.IntegrityConstraintViolation, match="no kb_approve audit row"):
        admin.commit()


def _session(owner) -> str:
    return owner.execute(
        "INSERT INTO session (resume_code_hash) VALUES (digest(gen_random_uuid()::text, 'sha256')) RETURNING id"
    ).fetchone()[0]


def test_purge_job_rights(owner, admin):
    sid = _session(owner)
    owner.execute("""INSERT INTO ai_call (session_id, job, attempt, model_requested, prompt_version, prompt_sha,
                                          masker_version, input_masked, input_sha, output, status)
                     VALUES (%s, 'word', 1, 'm', 'v1', repeat('a', 64), 'masker@1', '{}', repeat('b', 64), '{}', 'ok')""",
                  (sid,))
    owner.execute("INSERT INTO distress_flag (level, source, masked_excerpt) VALUES ('stress', 'word_list', '...')")
    owner.execute("""INSERT INTO rate_limit (bucket, key_hash, window_start, count)
                     VALUES ('resume_ip', digest('k', 'sha256'), now() - interval '2 days', 1)""")
    owner.execute("""INSERT INTO security_event (kind, window_start) VALUES ('admin_lockout', now() - interval '100 days')""")
    owner.commit()

    assert admin.execute("""UPDATE ai_call SET input_masked = NULL, output = NULL
                            WHERE created_at <= now()""").rowcount == 1   # real job: < now() - 30 days
    assert admin.execute("DELETE FROM distress_flag").rowcount == 1
    assert admin.execute("DELETE FROM rate_limit WHERE window_start < now() - interval '1 day'").rowcount == 1
    assert admin.execute("DELETE FROM security_event").rowcount == 1
    admin.commit()

    for stmt in ["UPDATE ai_call SET status = 'error'", "DELETE FROM ai_call",
                 "UPDATE distress_flag SET level = 'self_harm'", "DELETE FROM session"]:
        with pytest.raises(errors.InsufficientPrivilege):
            admin.execute(stmt)
        admin.rollback()


def test_student_flow_writes(student):
    sid = student.execute(
        """INSERT INTO session (resume_code_hash, token_hash)
           VALUES (digest('code', 'sha256'), digest('token', 'sha256')) RETURNING id""").fetchone()[0]
    student.execute("INSERT INTO session_event (session_id, kind) VALUES (%s, 'created')", (sid,))
    student.execute("""INSERT INTO turn (session_id, client_seq, kind, slot, input, value_code, response)
                       VALUES (%s, 1, 'answer', 'education.group', 'tap', 'pure_sci_bio', '{}')""", (sid,))
    student.execute("""INSERT INTO rate_limit (bucket, key_hash, window_start, count) VALUES
                       ('session_create_ip', digest('ip', 'sha256'), date_trunc('hour', now()), 1)
                       ON CONFLICT (bucket, key_hash, window_start) DO UPDATE SET count = rate_limit.count + 1""")
    student.execute("""INSERT INTO security_event (kind, window_start, count)
                       VALUES ('resume_bruteforce_suspected', date_trunc('hour', now()), 201)
                       ON CONFLICT DO NOTHING""")
    student.execute("""INSERT INTO ai_call (session_id, job, attempt, model_requested, prompt_version, prompt_sha,
                                            masker_version, input_sha, status)
                       VALUES (%s, 'understand', 1, 'm', 'v1', repeat('a', 64), 'masker@1', repeat('b', 64), 'ok')""",
                    (sid,))
    student.execute("INSERT INTO distress_flag (level, source, masked_excerpt, stage) VALUES ('stress', 'ai', '[hidden]', 'final_year')")
    student.execute("INSERT INTO unmatched_idea_log (idea_text_masked, stage, group_code) VALUES ('naan pilot', 'studying_12th', 'pure_sci_bio')")
    student.execute("UPDATE session SET token_hash = NULL, revoked_at = now() WHERE id = %s", (sid,))   # New student
    student.commit()
    with pytest.raises(errors.InsufficientPrivilege):
        student.execute("DELETE FROM session")


def test_max_five_active_admin_users(owner):
    for i in range(5):
        make_admin(owner, f"user{i}", ["editor"])
    owner.commit()
    with pytest.raises(errors.CheckViolation, match="at most 5"):
        make_admin(owner, "user5", ["editor"])
    owner.rollback()
    make_admin(owner, "user_inactive", ["editor"], active=False)   # inactive accounts don't count
    owner.commit()
    with pytest.raises(errors.CheckViolation):
        owner.execute("UPDATE admin_user SET active = true WHERE username = 'user_inactive'")


@pytest.mark.parametrize("roles", [[], ["counsellor"], ["editor", "logic_reviewer"]])
def test_admin_roles_are_the_four_roles(owner, roles):
    with pytest.raises(errors.CheckViolation):
        make_admin(owner, "bad", roles)
