"""v_metric_* views (migration 0009, YAA-92): exact values on synthetic sessions, edge cases,
no identifying columns, and grants (only app_admin reads them).

Each test seeds exactly the rows it needs on a fresh database, so every expected number can be
checked by hand from the seed. All times are fixed (T0 + offsets); nothing depends on now().
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest
from psycopg import errors

from conftest import alembic
from test_roles_and_grants import METRIC_VIEWS

T0 = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)
SHA = "a" * 64


def minutes(m: float) -> datetime:
    return T0 + timedelta(minutes=m)


# ---------------------------------------------------------------------------
# Seed helpers
# ---------------------------------------------------------------------------
def new_session(conn, **cols) -> str:
    cols.setdefault("expires_at", minutes(0))   # the session_touch trigger recomputes it
    names = ", ".join(cols)
    marks = ", ".join(["%s"] * len(cols))
    return conn.execute(
        f"""INSERT INTO session (resume_code_hash, {names})
            VALUES (decode(md5(random()::text) || md5(random()::text), 'hex'), {marks}) RETURNING id""",
        tuple(cols.values())).fetchone()[0]


def event(conn, sid, at_min, kind="state_change", from_state=None, to_state=None, reason=None):
    conn.execute(
        """INSERT INTO session_event (session_id, at, kind, from_state, to_state, reason)
           VALUES (%s, %s, %s, %s, %s, %s)""", (sid, minutes(at_min), kind, from_state, to_state, reason))


def c1(conn, sid, at_min):
    event(conn, sid, at_min, from_state="STAGE", to_state="CLARITY_BEFORE")


def report_shown(conn, sid, at_min):
    event(conn, sid, at_min, from_state="BUILDING", to_state="REPORT")


def ai_call(conn, sid, job="word", attempt=1, status="ok", fallback="none", at_min=0.0,
            tokens=(None, None), cost=None, n=1):
    for _ in range(n):
        conn.execute(
            """INSERT INTO ai_call (session_id, job, attempt, model_requested, prompt_version, prompt_sha,
                                    masker_version, input_sha, status, fallback, created_at,
                                    tokens_in, tokens_out, cost_usd)
               VALUES (%s, %s, %s, 'm', 'p1', %s, 'mk1', %s, %s, %s, %s, %s, %s, %s)""",
            (sid, job, attempt, SHA, SHA, status, fallback, minutes(at_min), tokens[0], tokens[1], cost))


def one(conn, view: str) -> dict:
    cur = conn.execute(f"SELECT * FROM {view}")
    cols = [d.name for d in cur.description]
    rows = cur.fetchall()
    assert len(rows) == 1, rows
    return dict(zip(cols, rows[0]))


def rows(conn, sql: str):
    return conn.execute(sql).fetchall()


def D(x: str) -> Decimal:
    return Decimal(x)


# ---------------------------------------------------------------------------
# MS-1 finish rate and MS-2 time taken
# ---------------------------------------------------------------------------
@pytest.fixture()
def flow(owner):
    """A: finished in 12 min of steady activity.
       B: finished, but a 25-minute gap (over 10) in the middle.
       C: answered C1, then a distress stop (never saw the report).
       D: answered C1 and left.
       E: never answered C1 (stopped at the stage question) but has later events.
       F: answered C1, hit distress, resumed and still finished (counts as finished, not a stop)."""
    s = {k: new_session(owner) for k in "ABCDEF"}
    c1(owner, s["A"], 0)
    event(owner, s["A"], 3, to_state="CONVERSATION", from_state="CLARITY_BEFORE")
    event(owner, s["A"], 8, to_state="QUIZ", from_state="CONVERSATION")
    report_shown(owner, s["A"], 12)

    c1(owner, s["B"], 0)
    event(owner, s["B"], 5, to_state="CONVERSATION", from_state="CLARITY_BEFORE")
    event(owner, s["B"], 30, to_state="QUIZ", from_state="CONVERSATION")      # 25 min after the last one
    report_shown(owner, s["B"], 34)

    c1(owner, s["C"], 0)
    event(owner, s["C"], 2, kind="distress_pause", reason="self_harm")

    c1(owner, s["D"], 0)

    event(owner, s["E"], 0, from_state="NEW", to_state="STAGE")
    report_shown(owner, s["E"], 20)                                            # no C1 event: out of every cohort

    c1(owner, s["F"], 0)
    event(owner, s["F"], 4, kind="distress_pause", reason="stress")
    event(owner, s["F"], 6, kind="distress_resume")
    report_shown(owner, s["F"], 10)
    owner.commit()
    return s


def test_completion_counts_and_rates(owner, flow):
    v = one(owner, "v_metric_completion")
    # C1 answered: A B C D F = 5 (E has no C1). Finished: A B F = 3. Distress stop: C only (F finished).
    assert v["sessions_c1_answered"] == 5
    assert v["sessions_finished"] == 3
    assert v["sessions_distress_stopped"] == 1
    assert v["sessions_dropped_other"] == 1                         # D
    assert v["finish_rate_of_all"] == D("0.6000")                   # 3 / 5
    assert v["finish_rate_excl_distress"] == D("0.7500")            # 3 / (5 - 1)
    assert v["target_met_of_all"] is False
    assert v["target"] == D("0.80")


def test_time_taken_ignores_gaps_over_ten_minutes_and_sessions_without_c1(owner, flow):
    v = one(owner, "v_metric_time_taken")
    # A: 3 + 5 + 4 = 12 min.  B: 5 + (25 skipped) + 4 = 9 min.  F: 4 + 2 + 4 = 10 min (every gap <= 10).
    # E has no C1 and C/D never saw the report, so only A, B and F are timed.
    assert v["sessions_timed"] == 3
    assert v["median_minutes"] == D("10.00")
    assert v["p80_minutes"] == D("11.20")      # sorted 9, 10, 12: 10 + 0.6 * (12 - 10)
    assert v["p90_minutes"] == D("11.60")      # 10 + 0.8 * (12 - 10)
    assert v["p80_target_met"] is True
    assert v["p80_target_minutes"] == D("15")


def test_a_gap_of_exactly_ten_minutes_counts_but_ten_and_a_bit_does_not(owner):
    a, b = new_session(owner), new_session(owner)
    c1(owner, a, 0)
    report_shown(owner, a, 10)                                      # 10:00 gap: counted
    c1(owner, b, 0)
    owner.execute("""INSERT INTO session_event (session_id, at, kind, from_state, to_state)
                     VALUES (%s, %s, 'state_change', 'BUILDING', 'REPORT')""",
                  (b, minutes(10) + timedelta(seconds=1)))          # 10:01 gap: dropped
    owner.commit()
    v = one(owner, "v_metric_time_taken")
    assert v["sessions_timed"] == 2
    assert v["median_minutes"] == D("5.00")                         # (10 + 0) / 2


def test_empty_database_returns_one_row_of_nulls_not_an_error(owner):
    assert one(owner, "v_metric_completion")["sessions_c1_answered"] == 0
    assert one(owner, "v_metric_completion")["finish_rate_of_all"] is None
    v = one(owner, "v_metric_time_taken")
    assert v["sessions_timed"] == 0 and v["median_minutes"] is None
    assert one(owner, "v_metric_ai_pass_rate")["pass_rate"] is None
    assert one(owner, "v_metric_determinism")["replays"] == 0
    assert one(owner, "v_metric_ratings")["sounds_like_you_n"] == 0
    assert one(owner, "v_metric_ai_cap")["students_over_cap"] == 0
    assert one(owner, "v_metric_ai_breaker")["open_now"] is False


# ---------------------------------------------------------------------------
# AI pass rate, calls per student, hourly, breaker
# ---------------------------------------------------------------------------
def test_ai_pass_rate_counts_first_attempts_that_are_ok_without_fallback(owner):
    s1, s2, s3 = new_session(owner), new_session(owner), new_session(owner)
    ai_call(owner, s1, "word")
    ai_call(owner, s1, "understand")
    ai_call(owner, s1, "report")                                    # 3 passes
    ai_call(owner, s2, "word", status="invalid")                    # failed first try ...
    ai_call(owner, s2, "word", attempt=2)                           # ... retry is not a new call
    ai_call(owner, s2, "understand", status="timeout", fallback="unclear")
    ai_call(owner, s3, "understand", fallback="unclear")            # ok, but ended in a fallback
    ai_call(owner, s3, "word", status="skipped_breaker", fallback="standard_wording")   # never sent
    owner.commit()
    v = one(owner, "v_metric_ai_pass_rate")
    assert v["calls"] == 6                      # attempt-1 rows that were sent: 3 + 2 + 1
    assert v["passed_first_try"] == 4           # status ok: 3 + 0 + 1
    assert v["passed_no_fallback"] == 3
    assert v["retries"] == 1
    assert v["skipped"] == 1
    assert v["first_try_rate"] == D("0.6667")
    assert v["pass_rate"] == D("0.5000")
    assert v["target_met"] is False


def test_ai_pass_rate_target_met_at_98_percent(owner):
    s = new_session(owner)
    ai_call(owner, s, "word", n=49)
    ai_call(owner, s, "word", status="invalid")                     # 49 / 50 = 98%
    owner.commit()
    v = one(owner, "v_metric_ai_pass_rate")
    assert v["pass_rate"] == D("0.9800") and v["target_met"] is True


def test_calls_per_student_distribution_and_cap(owner):
    s_small, s_retry, s_at_cap, s_over, s_skipped = (new_session(owner) for _ in range(5))
    ai_call(owner, s_small, "word")                                                  # 1 call
    ai_call(owner, s_retry, "word", status="invalid")                                # 2 conversation attempts
    ai_call(owner, s_retry, "word", attempt=2)
    ai_call(owner, s_retry, "report")                                                # + 1 report = 3
    ai_call(owner, s_retry, "report", attempt=2)                                     # report retry: not counted
    ai_call(owner, s_at_cap, "word", n=20)
    ai_call(owner, s_at_cap, "report")                                               # 20 + 1 = 21: at the cap
    ai_call(owner, s_over, "understand", n=21)                                       # 21 conversation calls: over
    ai_call(owner, s_skipped, "word", status="skipped_budget", n=5)                  # nothing was sent: no calls
    owner.commit()
    assert rows(owner, "SELECT calls_bucket, students FROM v_metric_ai_calls_per_student ORDER BY 1") == [
        (1, 1), (3, 1), (21, 2)]
    cap = one(owner, "v_metric_ai_cap")
    assert cap["students_with_calls"] == 4
    assert cap["students_over_cap"] == 1
    assert cap["students_at_cap"] == 2          # total of 21: s_at_cap and s_over
    assert cap["max_calls"] == 21
    assert cap["mean_calls"] == D("11.50")      # (1 + 3 + 21 + 21) / 4 = 11.5


def test_ai_calls_with_a_deleted_session_are_left_out_of_the_per_student_views(owner):
    s = new_session(owner)
    ai_call(owner, s, "word", n=2)
    owner.execute("DELETE FROM session WHERE id = %s", (s,))        # ai_call.session_id becomes NULL
    owner.commit()
    assert one(owner, "v_metric_ai_cap")["students_with_calls"] == 0
    assert one(owner, "v_metric_ai_pass_rate")["calls"] == 2        # but the call still counts for the pass rate


def test_calls_tokens_per_hour_and_breaker(owner):
    s = new_session(owner)
    ai_call(owner, s, "word", at_min=5, tokens=(100, 20), cost=D("0.001000"))
    ai_call(owner, s, "word", at_min=50, tokens=(50, 10), cost=D("0.000500"))
    ai_call(owner, s, "understand", at_min=70, tokens=(30, 5))
    ai_call(owner, s, "word", status="skipped_breaker", at_min=80)               # hour 11:00, not a call
    owner.execute("""INSERT INTO security_event (kind, at, window_start, count)
                     VALUES ('ai_breaker_open', %s, %s, 2000)""", (minutes(75), minutes(60)))
    owner.commit()
    got = rows(owner, """SELECT hour_start, calls, skipped_by_breaker, tokens_in, tokens_out, cost_usd,
                                breaker_opened FROM v_metric_ai_hourly ORDER BY 1""")
    assert got == [
        (minutes(0), 2, 0, 150, 30, D("0.001500"), 0),
        (minutes(60), 1, 1, 30, 5, D("0"), 1),
    ]
    b = one(owner, "v_metric_ai_breaker")
    assert b["times_opened"] == 1
    assert b["last_opened_at"] == minutes(75)
    assert b["open_now"] is False               # the event is for a past hour (2026-03-02)


def test_breaker_open_now_when_the_current_hour_has_an_event(owner):
    owner.execute("""INSERT INTO security_event (kind, window_start, count)
                     VALUES ('ai_breaker_open', date_trunc('hour', now()), 2001)""")
    owner.commit()
    assert one(owner, "v_metric_ai_breaker")["open_now"] is True


# ---------------------------------------------------------------------------
# Determinism replay
# ---------------------------------------------------------------------------
def pathway_result(conn, sid, output_hash, kind="final") -> str:
    return conn.execute(
        """INSERT INTO pathway_result (session_id, kind, container, input_hash, output_hash, kb_version, rules_version)
           VALUES (%s, %s, '{}'::jsonb, %s, %s, 1, 'r1') RETURNING id""",
        (sid, kind, SHA, output_hash)).fetchone()[0]


def test_determinism_all_replays_identical(owner):
    for i, h in enumerate(["b" * 64, "c" * 64, "d" * 64]):
        pr = pathway_result(owner, new_session(owner), h)
        owner.execute("INSERT INTO determinism_replay (pathway_result_id, replayed_at, replay_output_hash) VALUES (%s, %s, %s)",
                      (pr, minutes(i), h))
    owner.commit()
    v = one(owner, "v_metric_determinism")
    assert (v["replays"], v["identical"], v["mismatches"]) == (3, 3, 0)
    assert v["identical_rate"] == D("1.0000") and v["target_met"] is True
    assert v["last_replay_at"] == minutes(2)


def test_determinism_one_mismatch_fails_the_target(owner):
    pr1 = pathway_result(owner, new_session(owner), "b" * 64)
    pr2 = pathway_result(owner, new_session(owner), "c" * 64)
    for pr, h in [(pr1, "b" * 64), (pr2, "e" * 64)]:                 # second one differs
        owner.execute("INSERT INTO determinism_replay (pathway_result_id, replay_output_hash) VALUES (%s, %s)", (pr, h))
    owner.commit()
    v = one(owner, "v_metric_determinism")
    assert (v["replays"], v["identical"], v["mismatches"]) == (2, 1, 1)
    assert v["identical_rate"] == D("0.5000") and v["target_met"] is False


def test_determinism_with_no_replay_stored_is_not_a_pass(owner):
    pathway_result(owner, new_session(owner), "b" * 64)
    owner.commit()
    v = one(owner, "v_metric_determinism")
    assert v["replays"] == 0 and v["identical_rate"] is None and v["target_met"] is False


# ---------------------------------------------------------------------------
# Fallbacks
# ---------------------------------------------------------------------------
def test_fallback_mix_and_sessions(owner):
    a, b, c, d = (new_session(owner) for _ in range(4))
    for sid in (a, b, c, d):
        c1(owner, sid, 0)
    event(owner, a, 1, kind="mode_switch", reason="breaker")
    event(owner, b, 1, kind="mode_switch", reason="breaker")
    event(owner, c, 1, kind="mode_switch", reason="ai_failures")
    event(owner, c, 2, kind="fallback", reason="understand_invalid")
    event(owner, c, 3, kind="distress_pause", reason="stress")
    ai_call(owner, a, "understand", status="timeout", fallback="unclear")
    ai_call(owner, b, "word", status="invalid", fallback="standard_wording")
    ai_call(owner, b, "word", status="invalid", fallback="standard_wording")
    ai_call(owner, d, "word")                                                       # no fallback: not listed
    pr = pathway_result(owner, a, "b" * 64)
    owner.execute("""INSERT INTO report (session_id, pathway_result_id, source, test_version, parts)
                     VALUES (%s, %s, 'template', 't1', '[]'::jsonb)""", (a, pr))
    owner.execute("UPDATE session SET mode = 'tap_only', mode_reason = 'cap' WHERE id = %s", (b,))
    owner.commit()
    assert sorted(rows(owner, "SELECT category, reason, n FROM v_metric_fallback_mix")) == sorted([
        ("mode_switch", "breaker", 2),
        ("mode_switch", "ai_failures", 1),
        ("fallback_event", "understand_invalid", 1),
        ("ai_call", "unclear", 1),
        ("ai_call", "standard_wording", 2),
        ("template_report", "template", 1),
        ("cap_hit", "cap", 1),
        ("distress_pause", "stress", 1),
    ])
    v = one(owner, "v_metric_fallback_sessions")
    assert v["sessions_c1_answered"] == 4
    assert v["sessions_with_fallback"] == 3          # a, b, c have a fallback or mode_switch event
    assert v["sessions_without_fallback"] == 1       # d
    assert v["share_without_fallback"] == D("0.2500")


# ---------------------------------------------------------------------------
# Ratings
# ---------------------------------------------------------------------------
def test_ratings_sounds_like_you_and_clarity_rise(owner):
    a, b, c, d = (new_session(owner) for _ in range(4))
    for sid, kind, val in [
        (a, "clarity_before", 2), (a, "clarity_after", 4), (a, "sounds_like_you", 5),     # rose by 2
        (b, "clarity_before", 3), (b, "clarity_after", 3), (b, "sounds_like_you", 4),     # no change
        (c, "clarity_before", 4), (c, "clarity_after", 5), (c, "sounds_like_you", 3),     # rose by 1
        (d, "clarity_before", 1),                                                         # no "after": not a pair
        (d, "sounds_like_you", 4),
    ]:
        owner.execute("INSERT INTO rating (session_id, kind, value) VALUES (%s, %s, %s)", (sid, kind, val))
    owner.commit()
    v = one(owner, "v_metric_ratings")
    assert v["sounds_like_you_n"] == 4
    assert v["sounds_like_you_mean"] == D("4.00")                                         # (5 + 4 + 3 + 4) / 4
    assert v["sounds_like_you_target_met"] is True
    assert [v[f"sounds_like_you_{i}"] for i in range(1, 6)] == [0, 0, 1, 2, 1]
    assert v["clarity_pairs_n"] == 3
    assert v["clarity_before_mean"] == D("3.00")                                          # (2 + 3 + 4) / 3
    assert v["clarity_after_mean"] == D("4.00")                                           # (4 + 3 + 5) / 3
    assert v["clarity_rise_mean"] == D("1.00")                                            # (2 + 0 + 1) / 3
    assert v["clarity_rose_share"] == D("0.6667")
    assert v["clarity_target_met"] is True


def test_clarity_target_needs_half_the_students_to_rise(owner):
    a, b, c = (new_session(owner) for _ in range(3))
    for sid, before, after in [(a, 1, 5), (b, 3, 3), (c, 4, 4)]:                          # mean rise > 0, only 1 of 3 rose
        owner.execute("INSERT INTO rating (session_id, kind, value) VALUES (%s, 'clarity_before', %s), (%s, 'clarity_after', %s)",
                      (sid, before, sid, after))
    owner.commit()
    v = one(owner, "v_metric_ratings")
    assert v["clarity_rise_mean"] == D("1.33") and v["clarity_rose_share"] == D("0.3333")
    assert v["clarity_target_met"] is False


# ---------------------------------------------------------------------------
# Logs and security events
# ---------------------------------------------------------------------------
def test_unmatched_ideas_and_missing_degrees_are_counted_by_normalised_text(owner):
    for text, day in [("Drone  Pilot", 1), ("drone pilot", 3), ("  DRONE PILOT ", 3), ("Sound engineer", 2)]:
        owner.execute("INSERT INTO unmatched_idea_log (idea_text_masked, created_at) VALUES (%s, %s)",
                      (text, T0 + timedelta(days=day)))
    for text in ["B.Sc Aviation", "b.sc  aviation"]:
        owner.execute("INSERT INTO missing_degree_log (degree_text_masked, created_at) VALUES (%s, %s)", (text, T0))
    owner.commit()
    assert sorted(rows(owner, "SELECT idea_normalised, times_logged, first_seen, last_seen FROM v_metric_unmatched_ideas")) == [
        ("drone pilot", 3, (T0 + timedelta(days=1)).date(), (T0 + timedelta(days=3)).date()),
        ("sound engineer", 1, (T0 + timedelta(days=2)).date(), (T0 + timedelta(days=2)).date()),
    ]
    assert rows(owner, "SELECT degree_normalised, times_logged FROM v_metric_missing_degrees") == [("b.sc aviation", 2)]


def test_security_events_are_counts_only(owner):
    for kind, day, cnt in [("resume_bruteforce_suspected", 0, 120), ("resume_bruteforce_suspected", 0, 80),
                           ("admin_lockout", 0, 3), ("admin_lockout", 1, 5)]:
        at = T0 + timedelta(days=day)
        owner.execute("INSERT INTO security_event (kind, at, window_start, count) VALUES (%s, %s, %s, %s)",
                      (kind, at, at + timedelta(minutes=cnt), cnt))                    # distinct window per row
    owner.commit()
    assert sorted(rows(owner, "SELECT kind, day, events, total_count FROM v_metric_security_events")) == sorted([
        ("resume_bruteforce_suspected", T0.date(), 2, 200),
        ("admin_lockout", T0.date(), 1, 3),
        ("admin_lockout", (T0 + timedelta(days=1)).date(), 1, 5),
    ])


# ---------------------------------------------------------------------------
# Privacy: no column can identify a session
# ---------------------------------------------------------------------------
IDENTIFYING = {"session_id", "id", "trace_ref", "token_hash", "resume_code_hash", "resume_code", "client_seq",
               "input_masked", "output", "text_masked", "masked_excerpt", "flag_id", "pathway_result_id"}
ALLOWED_TEXT_COLUMNS = {("v_metric_unmatched_ideas", "idea_normalised"), ("v_metric_missing_degrees", "degree_normalised")}


def test_no_view_column_identifies_a_session(owner):
    cols = owner.execute(
        """SELECT table_name, column_name, data_type FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name LIKE 'v\\_metric\\_%'""").fetchall()
    assert {t for t, _, _ in cols} == METRIC_VIEWS
    bad = [(t, c) for t, c, _ in cols if c in IDENTIFYING or c.endswith("_id") or c.endswith("_hash")]
    assert bad == []
    uuids = [(t, c) for t, c, dt in cols if dt in ("uuid", "bytea", "jsonb", "json")]
    assert uuids == []
    free_text = [(t, c) for t, c, dt in cols if dt == "text" and (t, c) not in ALLOWED_TEXT_COLUMNS]
    # The remaining text columns are fixed vocabularies (category, reason, kind), not student text.
    assert sorted(free_text) == [("v_metric_fallback_mix", "category"), ("v_metric_fallback_mix", "reason"),
                                 ("v_metric_security_events", "kind")]


def test_views_hold_no_session_id_even_with_one_session_per_row(owner):
    """With a single student the view still returns only counts and rates."""
    sid = new_session(owner)
    c1(owner, sid, 0)
    report_shown(owner, sid, 5)
    ai_call(owner, sid, "word")
    owner.commit()
    for view in sorted(METRIC_VIEWS):
        for row in owner.execute(f"SELECT * FROM {view}").fetchall():
            assert str(sid) not in {str(x) for x in row}


# ---------------------------------------------------------------------------
# Grants: only app_admin
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("view", sorted(METRIC_VIEWS))
def test_app_student_cannot_read_a_metric_view(student, view):
    with pytest.raises(errors.InsufficientPrivilege):
        student.execute(f"SELECT * FROM {view}")


@pytest.mark.parametrize("view", sorted(METRIC_VIEWS))
def test_app_admin_can_read_a_metric_view_but_not_write_it(admin, view):
    admin.execute(f"SELECT * FROM {view}").fetchall()
    for priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert admin.execute("SELECT has_table_privilege('app_admin', %s, %s)", (view, priv)).fetchone()[0] is False


def test_app_admin_reads_the_views_without_any_grant_on_the_base_tables(owner, admin):
    sid = new_session(owner)
    c1(owner, sid, 0)
    owner.commit()
    assert admin.execute("SELECT sessions_c1_answered FROM v_metric_completion").fetchone()[0] == 1
    for table in ("session", "session_event", "rating", "report"):
        admin.rollback()
        with pytest.raises(errors.InsufficientPrivilege):
            admin.execute(f"SELECT 1 FROM {table} LIMIT 1")


def test_metric_views_have_no_public_privileges(owner):
    leaks = owner.execute(
        """SELECT table_name, grantee, privilege_type FROM information_schema.role_table_grants
            WHERE table_schema = 'public' AND table_name LIKE 'v\\_metric\\_%'
              AND grantee NOT IN ('app_admin', current_user)""").fetchall()
    assert leaks == []
    # determinism_replay is written by the replay job (0013: INSERT for app_admin only).
    assert owner.execute(
        """SELECT count(*) FROM information_schema.role_table_grants
            WHERE table_name = 'determinism_replay' AND grantee IN ('app_student', 'PUBLIC')""").fetchone()[0] == 0
    assert owner.execute(
        """SELECT array_agg(privilege_type::text ORDER BY privilege_type)::text[] FROM information_schema.role_table_grants
            WHERE table_name = 'determinism_replay' AND grantee = 'app_admin'""").fetchone()[0] == ["INSERT"]


# ---------------------------------------------------------------------------
# Migration 0009 up, down, up
# ---------------------------------------------------------------------------
def test_0009_up_down_up(empty_db_url):
    def views(url):
        with psycopg.connect(url) as c:
            return {r[0] for r in c.execute(
                "SELECT viewname FROM pg_views WHERE schemaname = 'public' AND viewname LIKE 'v\\_metric\\_%'")}
    assert alembic(empty_db_url, "upgrade", "head").returncode == 0
    assert views(empty_db_url) == METRIC_VIEWS
    res = alembic(empty_db_url, "downgrade", "0008")
    assert res.returncode == 0, res.stderr[-2000:]
    assert views(empty_db_url) == set()
    with psycopg.connect(empty_db_url) as c:
        assert c.execute("SELECT to_regclass('determinism_replay')").fetchone()[0] is None
    res = alembic(empty_db_url, "upgrade", "head")
    assert res.returncode == 0, res.stderr[-2000:]
    assert views(empty_db_url) == METRIC_VIEWS
