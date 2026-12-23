"""PostgreSQL `ConversationStore` (role `app_student`): the controller's state in `session`,
`slot_state`, `turn` and `distress_flag`, in one transaction per turn.

What the session columns cannot hold goes in `session.conv_extra` (migration 0012): the current
wording, the conversation clock, per-slot tap-only / asked / clarifier flags and masked "Other"
words, the pending sub-step and the masked student questions.
Nothing raw or personal is stored: typed text is masked before it reaches the controller (ADR-0009).

Concurrency: a turn with a `client_seq` writes `session` only if `last_seq` is still the value it
was loaded with; otherwise nothing is written and the caller gets 409 SEQ_GAP.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.conversation.service import Stored
from app.conversation.state import ConversationState, SlotState
from app.safety.errors import ApiError

_DB_STATUS = {"open": "open", "filled": "filled", "unknown": "dont_know"}
_MODEL_STATUS = {"open": "open", "filled": "filled", "dont_know": "unknown", "skipped": "unknown"}
_REASON_TO_DB = {"clock": "clock"}


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _extra(st: ConversationState) -> dict[str, Any]:
    return {
        "current_text": st.current_text,
        "current_source": st.current_source,
        "clock_seconds": st.clock_seconds,
        "last_turn_at": _iso(st.last_turn_at),
        "clarity_before": st.clarity_before,
        "student_questions": st.student_questions,
        "unknown_slots": st.unknown_slots,
        "nudging": st.nudging,
        "idea_choices": [list(c) for c in st.idea_choices],
        "corrections": st.corrections,
        "idea_choice": st.idea_choice,
        "profile_confirmed": st.profile_confirmed,
        "pending": st.pending,
        "slots": {
            code: {
                "asked": s.asked,
                "tap_only": s.tap_only,
                "off_topic_streak": s.off_topic_streak,
                "clarified": s.clarified,
                "highlighted": s.highlighted,
                "other_words": s.other_words,
                "group_words": s.group_words,
            }
            for code, s in st.slots.items()
        },
    }


def _from_rows(
    row: Any, slot_rows: list[Any], extra: dict[str, Any], release_default: str
) -> ConversationState:
    st = ConversationState(release=row.release or release_default)
    st.state, st.mode, st.mode_reason = row.state, row.mode, row.mode_reason
    st.stage, st.current_slot = row.stage, row.current_slot
    st.questions_used, st.ai_calls_used = row.questions_used, row.ai_calls_used
    st.paused_from, st.distress_level = row.paused_from_state, row.distress_level
    st.resume_armed = row.resume_armed_at is not None
    st.current_text, st.current_source = extra.get("current_text"), extra.get("current_source")
    st.clock_seconds = float(extra.get("clock_seconds") or 0.0)
    last = extra.get("last_turn_at")
    st.last_turn_at = datetime.fromisoformat(last) if last else None
    st.clarity_before = extra.get("clarity_before")
    st.student_questions = list(extra.get("student_questions") or [])
    st.unknown_slots = list(extra.get("unknown_slots") or [])
    st.nudging = bool(extra.get("nudging", False))
    st.idea_choices = [(str(c[0]), str(c[1])) for c in extra.get("idea_choices") or []]
    st.corrections = list(extra.get("corrections") or [])
    st.idea_choice = extra.get("idea_choice")
    st.profile_confirmed = bool(extra.get("profile_confirmed"))
    st.pending = extra.get("pending")
    flags = extra.get("slots") or {}
    for r in slot_rows:
        f = flags.get(r.slot, {})
        st.slots[r.slot] = SlotState(
            status=_MODEL_STATUS.get(r.status, "open"),  # type: ignore[arg-type]
            value=r.value,
            attempts=r.attempts,
            off_topic_streak=int(f.get("off_topic_streak", 0)),
            tap_only=bool(f.get("tap_only", False)),
            asked=bool(f.get("asked", r.status != "open")),
            clarified=bool(f.get("clarified", False)),
            highlighted=bool(f.get("highlighted", False)),
            other_words=f.get("other_words"),
            group_words=f.get("group_words"),
        )
    return st


_SESSION_COLS = (
    "id, state, mode, mode_reason, release, stage, current_slot, last_seq, questions_used, "
    "ai_calls_used, paused_from_state, distress_level, resume_armed_at, conv_extra"
)


class PgConversationStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def load(self, session_id: UUID) -> Stored | None:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(f"SELECT {_SESSION_COLS} FROM session WHERE id = :id"), {"id": session_id}
            )
            row = res.first()
            if row is None:
                return None
            slots = (
                await conn.execute(
                    text(
                        "SELECT slot, status, attempts, value FROM slot_state "
                        "WHERE session_id = :id"
                    ),
                    {"id": session_id},
                )
            ).all()
            turns = (
                await conn.execute(
                    text("SELECT client_seq, response FROM turn WHERE session_id = :id"),
                    {"id": session_id},
                )
            ).all()
        state = _from_rows(row, list(slots), row.conv_extra or {}, "R1")
        stored = Stored(state, row.last_seq, {int(t[0]): t[1] for t in turns})
        stored.base_seq = row.last_seq
        return stored

    async def save(
        self,
        session_id: UUID,
        stored: Stored,
        *,
        seq: int | None,
        response: dict[str, Any] | None,
        kind: str = "answer",
        now: datetime | None = None,
    ) -> None:
        st = stored.state
        params = {
            "id": session_id, "state": st.state, "mode": st.mode,
            "reason": _REASON_TO_DB.get(st.mode_reason or "", st.mode_reason),
            "stage": st.stage, "slot": st.current_slot, "used": min(st.questions_used, 13),
            "calls": min(st.ai_calls_used, 20), "paused": st.paused_from,
            "level": st.distress_level, "armed": st.resume_armed,
            "sq": min(len(st.student_questions), 3), "extra": _dumps(_extra(st)),
            "seq": seq, "base": stored.base_seq, "now": now,
        }  # fmt: skip
        async with self._engine.begin() as conn:
            old = (
                await conn.execute(
                    text("SELECT state, mode FROM session WHERE id = :id FOR UPDATE"),
                    {"id": session_id},
                )
            ).first()
            if old is None:
                raise ApiError(401, "UNAUTHENTICATED")
            res = await conn.execute(
                text(
                    "UPDATE session SET state = :state, mode = :mode, mode_reason = :reason, "
                    "stage = :stage, current_slot = :slot, questions_used = :used, "
                    "ai_calls_used = :calls, paused_from_state = :paused, "
                    "distress_level = :level, student_questions_used = :sq, "
                    "resume_armed_at = CASE WHEN CAST(:armed AS boolean) "
                    "THEN COALESCE(resume_armed_at, now()) ELSE NULL END, "
                    "conv_extra = CAST(:extra AS jsonb), "
                    "last_seq = COALESCE(CAST(:seq AS integer), last_seq), "
                    "last_activity_at = COALESCE(CAST(:now AS timestamptz), last_activity_at) "
                    "WHERE id = :id AND (CAST(:seq AS integer) IS NULL "
                    "OR last_seq = CAST(:base AS integer))"
                ),
                params,
            )
            if not res.rowcount:
                cur = (
                    await conn.execute(
                        text("SELECT last_seq FROM session WHERE id = :id"), {"id": session_id}
                    )
                ).scalar_one()
                raise ApiError(409, "SEQ_GAP", {"expected_seq": cur + 1})
            await _slots(conn, session_id, st, seq)
            await _confirmation(conn, session_id, st, now)
            if seq is not None and response is not None:
                await conn.execute(
                    text(
                        "INSERT INTO turn (session_id, client_seq, kind, response) "
                        "VALUES (:id, :seq, :kind, CAST(:resp AS jsonb))"
                    ),
                    {"id": session_id, "seq": seq, "kind": kind, "resp": _dumps(response)},
                )
            await _events(conn, session_id, old, st)
            flag = st.pending_distress_flag
            if flag is not None:
                await conn.execute(
                    text(
                        "INSERT INTO distress_flag "
                        "(level, source, masked_excerpt, stage, question) "
                        "VALUES (:lv, :src, :ex, :stage, :q)"
                    ),
                    {
                        "lv": flag.level, "src": flag.source, "ex": flag.masked_excerpt[:200],
                        "stage": flag.stage, "q": st.current_slot,
                    },
                )  # fmt: skip
        st.pending_distress_flag = None
        stored.base_seq = seq if seq is not None else stored.base_seq


async def _slots(conn: AsyncConnection, sid: UUID, st: ConversationState, seq: int | None) -> None:
    for code, s in st.slots.items():
        if s.status == "open" and not s.asked and s.attempts == 0:
            continue
        value = s.value if s.status != "open" else None
        if s.status == "unknown":
            value = "unknown"
        await conn.execute(
            text(
                "INSERT INTO slot_state (session_id, slot, status, attempts, value, last_seq, "
                "updated_at) VALUES (:id, :slot, :status, :att, CAST(:val AS jsonb), :seq, now()) "
                "ON CONFLICT (session_id, slot) DO UPDATE SET status = EXCLUDED.status, "
                "attempts = EXCLUDED.attempts, value = EXCLUDED.value, "
                "last_seq = COALESCE(EXCLUDED.last_seq, slot_state.last_seq), updated_at = now()"
            ),
            {
                "id": sid, "slot": code, "status": _DB_STATUS[s.status],
                "att": min(s.attempts, 2), "val": None if value is None else _dumps(value),
                "seq": seq,
            },
        )  # fmt: skip


async def _confirmation(
    conn: AsyncConnection, sid: UUID, st: ConversationState, now: datetime | None
) -> None:
    """The `confirmation_round` row (summary shown, idea choices, the choice, corrections). The
    quiz reads `idea_choice` from it. Written from the first CONFIRMATION save on."""
    if st.state != "CONFIRMATION" and not st.profile_confirmed:
        return
    filled = {c: s.value for c, s in st.slots.items() if s.status == "filled"}
    await conn.execute(
        text(
            "INSERT INTO confirmation_round "
            "(session_id, summary, idea_choices, idea_choice, corrections, confirmed_at) "
            "VALUES (:id, CAST(:summary AS jsonb), CAST(:ids AS text[]), :choice, "
            "CAST(:corr AS jsonb), CASE WHEN CAST(:done AS boolean) THEN now() END) "
            "ON CONFLICT (session_id) DO UPDATE SET summary = EXCLUDED.summary, "
            "idea_choices = EXCLUDED.idea_choices, idea_choice = EXCLUDED.idea_choice, "
            "corrections = EXCLUDED.corrections, "
            "confirmed_at = COALESCE(confirmation_round.confirmed_at, EXCLUDED.confirmed_at)"
        ),
        {
            "id": sid, "summary": _dumps(filled), "ids": [c for c, _ in st.idea_choices],
            "choice": st.idea_choice, "corr": _dumps(st.corrections),
            "done": st.profile_confirmed,
        },
    )  # fmt: skip


async def _events(conn: AsyncConnection, sid: UUID, old: Any, st: ConversationState) -> None:
    kind = None
    if st.state != old.state:
        kind = (
            "distress_pause"
            if st.state == "PAUSED_DISTRESS"
            else "distress_resume"
            if old.state == "PAUSED_DISTRESS"
            else "state_change"
        )
    if kind:
        await conn.execute(
            text(
                "INSERT INTO session_event (session_id, kind, from_state, to_state) "
                "VALUES (:id, :k, :f, :t)"
            ),
            {"id": sid, "k": kind, "f": old.state, "t": st.state},
        )
    if st.mode != old.mode:
        await conn.execute(
            text(
                "INSERT INTO session_event (session_id, kind, reason) "
                "VALUES (:id, 'mode_switch', :r)"
            ),
            {"id": sid, "r": st.mode_reason},
        )
