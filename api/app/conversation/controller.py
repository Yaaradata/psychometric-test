"""The conversation controller: a deterministic state machine (spec §4.2, §4.3; ADR-0003).

Code decides everything here: which slot is next, what counts, when a slot or the whole session
goes tap-only, when the conversation ends, and what is saved. AI is used for two things only, and
only through the AI2 gateway: wording a question (`word`) and reading a typed answer
(`understand`). An AI failure never blocks the student: wording falls back to the standard text
and a failed read counts as `unclear`.

Hard limits (spec §10.2, FR-15) and where they are enforced:
* 2 unclear answers on a slot → tap-only for that slot; "Not sure" → `unknown`   `_unclear`
* 12 questions (+ 1 confirmation round), re-asks of the same slot are free         `_show_next`
* a filled slot is never asked again                                               `_next_slot`
* 6:00 conversation clock → tap-only for the rest, never back to `ai`             `_tick_clock`
* AI wording ≤ 25 words and one question, else standard wording                    `_word`
* 2 off-topic answers in a row on a slot → tap-only for that slot                  `_off_topic`
* 3 student questions answered in chat, then "I'll add that to your report"        `_student_q`
* Skip only on optional slots                                                      `answer`

Not here yet (BE11): multi-slot fill, contradictions and their clarifier, the confirmation round's
edits, and "Other" follow-ups. Items for slots other than the current one are ignored for now.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final, Literal
from uuid import UUID

from opentelemetry import trace

from app.ai import contracts as c
from app.ai.contracts import AiOutcome
from app.conversation import slots as sl
from app.conversation.ai import (
    AiResult,
    ConversationAi,
    Snippet,
    UnderstandOut,
    sentence_count,
    word_problems,
)
from app.conversation.slots import Catalogue, Slot
from app.conversation.state import ConversationState, DistressFlag
from app.report.parts import NUDGE_MIN_UNKNOWN
from app.safety import distress
from app.safety.errors import ApiError
from app.safety.guardrails import (
    GuardrailRules,
    banned_hits,
    insert_exam_dates_line,
    safe_or_none,
    word_count,
)
from app.safety.masker import MaskedText
from app.safety.screen import Screened, excerpt, screen_typed_text
from app.session.views import BotMessage, Distress, Option, Step, SummaryItem

_tracer = trace.get_tracer("career-guide-api")

MAX_QUESTIONS: Final = 12
MAX_ATTEMPTS: Final = 2
MAX_OFF_TOPIC: Final = 2
MAX_STUDENT_QUESTIONS: Final = 3
CLOCK_LIMIT_S: Final = 6 * 60
CLOCK_GAP_S: Final = 10 * 60
MIN_CONFIDENCE: Final = 0.7
MAX_TEXT: Final = 500
TAP_CLOCK: Final = "clock"
"""`session.mode_reason` for the 6:00 clock. Needs adding to the DB CHECK (see the PR)."""

CONVERSING: Final = frozenset({"NEW", "STAGE", "CLARITY_BEFORE", "CONVERSATION"})


@dataclass(frozen=True)
class Strings:
    """Student-facing lines (FR-22). Defaults are the prototype's approved wording."""

    unclear_first: str = "Sorry, I didn’t catch that. Could you tap one of the buttons?"
    unclear_tap_only: str = "No problem. Please tap an answer. If you are not sure, tap “Not sure”."
    dont_know: str = "That’s completely fine."
    off_topic: str = "Let’s come back to your plans."
    off_topic_tap_only: str = "Let’s keep going. Please tap an answer."
    no_kb_answer: str = "I don't have that information yet."
    add_to_report: str = "I’ll add that to your report."
    clock: str = (
        "We have been chatting for 6 minutes, so I will show buttons for the rest. "
        "Same questions, no typing."
    )


class StartFresh(Exception):  # noqa: N818 - a signal, not an error
    """distress/resume `start_fresh`: the session service makes a new session, revokes this one."""


@dataclass
class Controller:
    catalogue: Catalogue
    ai: ConversationAi
    distress_terms: Sequence[distress.DistressTerm] = ()
    snippets: Callable[[MaskedText], Sequence[Snippet]] = lambda _t: ()
    rules: GuardrailRules | None = None
    strings: Strings = field(default_factory=Strings)
    call_cap: int = 20
    distress_copy: Mapping[str, tuple[str | None, str | None]] = field(default_factory=dict)
    """level → (message, helpline_block), both from approved KB rows."""
    career_titles: Mapping[str, str] = field(default_factory=dict)
    """Approved career id → title, for the "is this the career you meant" choices."""

    # ------------------------------------------------------------------ the turn

    async def answer(
        self,
        session_id: UUID,
        current: ConversationState,
        *,
        slot: str,
        input: Literal["tap", "text", "skip"],
        value: str | int | list[str] | None,
        text: str | None,
        now: datetime,
    ) -> ConversationState:
        """One student answer → the next state. Raises `ApiError` for a request that does not
        fit the current step; nothing is changed then."""
        if current.state == "PAUSED_DISTRESS":
            raise ApiError(409, "SESSION_PAUSED")
        if current.state not in CONVERSING:
            raise ApiError(409, "STATE_CONFLICT")
        expected = self._expected_slot(current)
        if slot != expected:
            raise ApiError(409, "STATE_CONFLICT")
        st = current.copy()
        st.messages = []
        st.resume_armed = False
        with _tracer.start_as_current_span("conversation.answer") as span:
            span.set_attribute("cg.slot", slot)
            span.set_attribute("cg.input", input)
            screened = None
            if input == "text" and text:
                # Every typed message is masked and word-list checked first, whatever the step,
                # mode or length: a distress hit pauses even where typing is not accepted
                # (ai-call-design §10, spec §4.7). The raw text goes no further than this call.
                screened = screen_typed_text(text, self.distress_terms)
                if not screened.ai_allowed:
                    if st.state == "CONVERSATION":
                        self._tick_clock(st, now)
                    self._pause(st, screened.distress.db_level or "self_harm", "word_list",
                                screened.text, now)  # fmt: skip
                    span.set_attribute("cg.state", st.state)
                    return st
            if st.state in ("NEW", "STAGE"):
                self._answer_stage(st, input, value)
            elif st.state == "CLARITY_BEFORE":
                await self._answer_clarity(session_id, st, input, value, now)
            else:
                await self._answer_slot(session_id, st, input, value, screened, text, now)
            span.set_attribute("cg.state", st.state)
            span.set_attribute("cg.mode", st.mode)
            span.set_attribute("cg.questions_used", st.questions_used)
        return st

    def _expected_slot(self, st: ConversationState) -> str | None:
        if st.state in ("NEW", "STAGE"):
            return sl.STAGE_SLOT
        if st.state == "CLARITY_BEFORE":
            return sl.CLARITY_SLOT
        return st.current_slot

    def _answer_stage(self, st: ConversationState, input: str, value: object) -> None:
        allowed = {o.value for o in self.catalogue.stage_options(st.release)}
        if input != "tap" or not isinstance(value, str) or value not in allowed:
            raise _invalid("value" if input == "tap" else "input")  # C1: buttons, no skip
        st.stage = value
        st.slot(sl.STAGE_SLOT).status = "filled"
        st.slot(sl.STAGE_SLOT).value = value
        st.slot(sl.STAGE_SLOT).asked = True
        st.questions_used = 1  # C1 is question 1 (spec §6.1)
        if sl.STAGE_NUM[value] == 4:
            year = st.slot("education.year")
            year.status, year.value = "filled", "final"
        st.state = "CLARITY_BEFORE"
        st.current_slot = None

    async def _answer_clarity(
        self, sid: UUID, st: ConversationState, input: str, value: object, now: datetime
    ) -> None:
        if input == "tap":
            v = _as_int(value)
            if v is None or not 1 <= v <= 5:
                raise _invalid("value")
            st.clarity_before = v
        elif input != "skip":
            raise _invalid("input")
        # Not counted (FR-11). The conversation clock starts now.
        st.state = "CONVERSATION"
        st.last_turn_at = now
        await self._show_next(sid, st)

    async def _answer_slot(
        self,
        sid: UUID,
        st: ConversationState,
        input: str,
        value: object,
        screened: Screened | None,
        text: str | None,
        now: datetime,
    ) -> None:
        assert st.current_slot is not None and st.stage is not None
        slot = self.catalogue_slot(st.current_slot)
        ss = st.slot(slot.code)
        crossed = self._tick_clock(st, now)
        if input == "skip":
            if not slot.optional:
                raise _invalid("input")
            self._save_unknown(st, slot.code)
        elif input == "tap":
            self._save(st, slot, self._validate_tap(st, slot, value))
        elif input == "text":
            if screened is None or text is None or not text.strip():
                raise _invalid("text")
            if len(text) > MAX_TEXT:
                raise ApiError(422, "TEXT_TOO_LONG", {"fields": [{"path": "text"}]})
            if not self._allows_text(st, slot):
                if crossed:  # typed just as the clock ran out: show it again as buttons
                    return
                raise _invalid("input")
            await self._answer_text(sid, st, slot, screened, now)
            if st.state == "PAUSED_DISTRESS" or ss.status == "open":
                return
        else:
            raise _invalid("input")
        await self._show_next(sid, st)

    # ------------------------------------------------------------------ typed answers

    async def _answer_text(
        self, sid: UUID, st: ConversationState, slot: Slot, screened: Screened, now: datetime
    ) -> None:
        """One `understand` call on the masked, word-list-checked text (spec §4.3 5-6, §4.7)."""
        assert st.stage is not None
        found = list(self.snippets(screened.text))[:3]
        res = None
        if self._may_call_ai(st):
            res = await self.ai.understand(
                sid,
                stage=st.stage,
                current_slot=slot.code,
                question_shown=st.current_text or slot.text(st.stage),
                slots=[self._slot_doc(st, slot)],
                snippets=found,
                text=screened.text,
            )
            self._account(st, res)
        if res is None or res.output is None:
            self._unclear(st, slot)
            return
        out = UnderstandOut.model_validate(res.output)
        level, source = distress.combine(screened.distress, out.distress)
        if level is not None:
            self._pause(st, level, source or "ai", screened.text, now)
            return
        ss = st.slot(slot.code)
        if out.kind != "off_topic":
            ss.off_topic_streak = 0
        if out.kind == "student_question":
            self._student_q(st, screened.text, out, found)
        elif out.kind == "off_topic":
            self._off_topic(st, slot, out.reply)
        elif out.kind == "dont_know" and slot.optional:
            self._save_unknown(st, slot.code)
            st.messages.append(_msg("kind_line", self.strings.dont_know, "standard"))
        elif out.kind == "answer":
            accepted = self._accept(st, slot, out, screened.text)
            if accepted is None:
                self._unclear(st, slot)
            else:
                self._save(st, slot, accepted)
        else:  # unclear, or dont_know on a required slot
            self._unclear(st, slot)

    def _accept(
        self, st: ConversationState, slot: Slot, out: UnderstandOut, text: MaskedText
    ) -> Any:
        """Code accepts an AI item only for the current slot, with allowed codes and confidence
        ≥ 0.7 (§6.2). Items for other slots wait for BE11 (multi-slot fill)."""
        allowed = {o.value for o in self._options(st, slot)}
        for item in out.items:
            if item.slot != slot.code or item.confidence < MIN_CONFIDENCE:
                continue
            vals = item.value if isinstance(item.value, list) else [item.value]
            if slot.code == sl.IDEA_SLOT and vals == [sl.NOT_SURE]:
                return sl.NOT_SURE
            if slot.input == "multi" and isinstance(item.value, list):
                if 0 < len(vals) <= (slot.max_select or 1) and set(vals) <= allowed:
                    return list(vals)
            elif not isinstance(item.value, list) and item.value in allowed:
                return [item.value] if slot.input == "multi" else item.value
        if slot.input == "text":
            # The free text itself is the value (stored masked); career matching is ADR-0011.
            value: dict[str, Any] = {"text": str(text)}
            if slot.code == sl.IDEA_SLOT:
                value["matched_career_ids"] = []
            return value
        return None

    def _student_q(
        self, st: ConversationState, text: MaskedText, out: UnderstandOut, found: Sequence[Snippet]
    ) -> None:
        """FR-17: answered from KB snippets only, ≤ 2 sentences; not counted, no attempt used."""
        st.student_questions.append(str(text))
        if len(st.student_questions) > MAX_STUDENT_QUESTIONS:
            st.messages.append(_msg("notice", self.strings.add_to_report, "standard"))
            return
        reply = self._kb_reply(out, found)
        if reply is None:
            st.messages.append(_msg("kb_answer", self.strings.no_kb_answer, "standard"))
        else:
            st.messages.append(_msg("kb_answer", reply, "kb"))

    def _kb_reply(self, out: UnderstandOut, found: Sequence[Snippet]) -> str | None:
        ids = {s.id for s in found}
        used = set(out.kb_ids_used)
        reply = (out.reply or "").strip()
        if not reply or not used or not used <= ids:
            return None
        if sentence_count(reply) > 2 or word_count(reply) > 45:
            return None
        exams = [s.name for s in found if s.type == "exam" and s.id in used]
        if exams:
            reply = insert_exam_dates_line(reply, exams)
        if self.rules is not None:
            return safe_or_none(reply, self.rules, container_ids=ids, ids_used=used, max_chars=400)
        return reply

    def _off_topic(self, st: ConversationState, slot: Slot, reply: str | None) -> None:
        ss = st.slot(slot.code)
        ss.off_topic_streak += 1
        if ss.off_topic_streak >= MAX_OFF_TOPIC:
            ss.tap_only = True
            st.messages.append(_msg("notice", self.strings.off_topic_tap_only, "standard"))
            return
        line, source = self.strings.off_topic, "standard"
        if reply and word_count(reply) <= 20 and self._safe(reply):
            line, source = reply.strip(), "ai"
        st.messages.append(_msg("reply", line, source))

    def _unclear(self, st: ConversationState, slot: Slot) -> None:
        ss = st.slot(slot.code)
        ss.attempts = min(ss.attempts + 1, MAX_ATTEMPTS)
        if ss.attempts >= MAX_ATTEMPTS:
            ss.tap_only = True
            st.messages.append(_msg("notice", self.strings.unclear_tap_only, "standard"))
        else:
            st.messages.append(_msg("notice", self.strings.unclear_first, "standard"))
        # The re-ask uses the standard wording and buttons (no extra word call).
        st.current_text, st.current_source = slot.text(st.stage or ""), "standard"

    # ------------------------------------------------------------------ taps and saving

    def _validate_tap(self, st: ConversationState, slot: Slot, value: object) -> Any:
        allowed = {o.value for o in self._options(st, slot)}
        if self._not_sure_offered(st, slot) and value == sl.NOT_SURE:
            return None  # → unknown
        if slot.input == "multi":
            vals = [value] if isinstance(value, str) else value
            if (
                not isinstance(vals, list)
                or not 0 < len(vals) <= (slot.max_select or 1)
                or len(set(vals)) != len(vals)
                or not all(isinstance(v, str) and v in allowed for v in vals)
            ):
                raise _invalid("value")
            return list(vals)
        v = str(value) if isinstance(value, int) and not isinstance(value, bool) else value
        if not isinstance(v, str) or v not in allowed:
            raise _invalid("value")
        return v

    def _save(self, st: ConversationState, slot: Slot, value: Any) -> None:
        if value is None:
            self._save_unknown(st, slot.code)
            return
        ss = st.slot(slot.code)
        ss.status, ss.value, ss.off_topic_streak = "filled", value, 0
        if slot.code in st.unknown_slots:
            st.unknown_slots.remove(slot.code)

    def _save_unknown(self, st: ConversationState, code: str) -> None:
        ss = st.slot(code)
        ss.status, ss.value = "unknown", sl.UNKNOWN
        if code not in st.unknown_slots:
            st.unknown_slots.append(code)

    # ------------------------------------------------------------------ choosing the next step

    async def _show_next(self, sid: UUID, st: ConversationState) -> None:
        nxt = self._next_slot(st)
        if nxt is None:
            self._leave(st)
            return
        ss = st.slot(nxt.code)
        if not ss.asked:
            lead = sl.follows(nxt, sl.STAGE_NUM[st.stage or "studying_12th"])
            part_of_last = lead is not None and lead == st.current_slot and st.slot(lead).asked
            if not part_of_last:
                if st.questions_used >= MAX_QUESTIONS:
                    self._leave(st)
                    return
                st.questions_used += 1
            ss.asked = True
        st.current_slot = nxt.code
        await self._word(sid, st, nxt)

    def _next_slot(self, st: ConversationState) -> Slot | None:
        """The highest-priority applicable slot that is still open (QF-9, FR-12, FR-13).
        A filled or unknown slot is never picked again (AC-19)."""
        assert st.stage is not None
        for s in self.catalogue.applicable(st.stage):
            if st.slot(s.code).status != "open":
                continue
            if s.needs_idea and not _has_idea(st):
                continue
            return s
        return None

    def _leave(self, st: ConversationState) -> None:
        """Spec §4.3 step 9: every applicable slot still empty becomes `unknown`."""
        assert st.stage is not None
        for s in self.catalogue.applicable(st.stage):
            if st.slot(s.code).status == "open" and not (s.needs_idea and not _has_idea(st)):
                self._save_unknown(st, s.code)
        if st.nudging:  # FR-49: the report is rebuilt from the answers (no confirmation round)
            st.nudging, st.state = False, "BUILDING"
            st.current_slot, st.current_text, st.current_source = None, None, None
            return
        st.state = "CONFIRMATION"
        st.current_slot, st.current_text, st.current_source = None, None, None
        st.idea_choices = self._idea_choices(st)

    async def _word(self, sid: UUID, st: ConversationState, slot: Slot) -> None:
        assert st.stage is not None
        standard = slot.text(st.stage)
        st.current_text, st.current_source = standard, "standard"
        if not self._may_call_ai(st) or st.slot(slot.code).tap_only:
            return
        remaining = self.call_cap - st.ai_calls_used
        open_left = sum(
            1 for s in self.catalogue.applicable(st.stage) if st.slot(s.code).status == "open"
        )
        if remaining <= open_left + 1:  # understand has priority (ai-call-design §2 rule 2)
            return
        res = await self.ai.word(
            sid,
            slot=slot.code,
            stage=st.stage,
            standard=standard,
            options=[o.label for o in self._options(st, slot)],
        )
        self._account(st, res)
        if res is None or res.output is None:
            return
        text = str(res.output.get("text", "")).strip()
        if word_problems(text, slot.code, str(res.output.get("slot", ""))) or not self._safe(text):
            return  # standard wording (AC-18)
        st.current_text, st.current_source = text, "ai"

    # ------------------------------------------------------------------ limits and modes

    def _tick_clock(self, st: ConversationState, now: datetime) -> bool:
        """Adds the time since the last turn (gaps over 10 minutes don't count). Returns True
        when this turn crossed 6:00 and switched the session to tap-only (AC-17)."""
        if st.last_turn_at is not None:
            gap = (now - st.last_turn_at).total_seconds()
            if 0 <= gap <= CLOCK_GAP_S:
                st.clock_seconds += gap
        st.last_turn_at = now
        if st.clock_seconds >= CLOCK_LIMIT_S and st.mode == "ai":
            self._tap_only(st, TAP_CLOCK)
            st.messages.append(_msg("notice", self.strings.clock, "standard"))
            return True
        return False

    def _tap_only(self, st: ConversationState, reason: str) -> None:
        """`ai → tap_only`, never back (FB-2). There is no code path that sets `ai` again."""
        if st.mode == "ai":
            st.mode, st.mode_reason = "tap_only", reason

    def _account(self, st: ConversationState, res: AiResult | None) -> None:
        if res is None:
            return
        out: AiOutcome = res.outcome
        st.ai_calls_used = min(self.call_cap, st.ai_calls_used + out.attempts)
        if out.tap_only_reason:
            self._tap_only(st, out.tap_only_reason)
        elif st.ai_calls_used >= self.call_cap:
            self._tap_only(st, c.TAP_CAP)

    def _may_call_ai(self, st: ConversationState) -> bool:
        return st.mode == "ai" and st.ai_calls_used < self.call_cap

    def _allows_text(self, st: ConversationState, slot: Slot) -> bool:
        return st.mode == "ai" and not st.slot(slot.code).tap_only

    def _not_sure_offered(self, st: ConversationState, slot: Slot) -> bool:
        """Tap-only slots get "Not sure" (saved as unknown) unless the slot is required (PR-1)."""
        tap = st.mode == "tap_only" or st.slot(slot.code).tap_only
        return tap and slot.optional

    def _safe(self, text: str) -> bool:
        if self.rules is None:
            return True
        return not banned_hits(text, self.rules.banned_phrases)

    def _pause(
        self, st: ConversationState, level: str, source: str, text: MaskedText, now: datetime
    ) -> None:
        """§4.7: the career questions stop; nothing continues without a tap (FR-06).

        Also queues the `distress_flag` row (architecture §3, ADR-0008): level, source, masked
        excerpt, stage and date, no session id in the reviewer view. The store writes it in the
        same transaction as the state and clears `pending_distress_flag`."""
        lvl: Literal["stress", "self_harm"] = "self_harm" if level == "self_harm" else "stress"
        st.paused_from = st.state
        st.distress_level = lvl
        st.state = "PAUSED_DISTRESS"
        st.messages = []
        st.pending_distress_flag = DistressFlag(
            level=lvl,
            source=source if source in ("word_list", "ai", "both") else "ai",  # type: ignore[arg-type]
            masked_excerpt=str(excerpt(text)),
            stage=st.stage,
            at=now,
        )

    # ------------------------------------------------------------------ nudge (FR-49)

    def nudge(self, current: ConversationState) -> ConversationState:
        """From the report: reopens the unknown stage slots as tap-only steps (no AI, not
        counted again). Answers come through `answer`; after the last one the state is
        `BUILDING` and the report is rebuilt. Asking again while nudging returns the same step."""
        if current.state == "PAUSED_DISTRESS":
            raise ApiError(409, "SESSION_PAUSED")
        if current.state == "CONVERSATION" and current.nudging:
            return current
        if current.state not in ("REPORT", "DONE") or current.stage is None:
            raise ApiError(409, "STATE_CONFLICT")
        st = current.copy()
        st.messages = []
        reopen = [
            s
            for s in self.catalogue.applicable(st.stage or "")
            if s.code in st.unknown_slots
            and s.input != "text"  # a free-text slot has no tap options
            and not (s.needs_idea and not _has_idea(st))
        ]
        if len(st.unknown_slots) < NUDGE_MIN_UNKNOWN or not reopen:
            raise ApiError(409, "STATE_CONFLICT")
        for s in reopen:
            ss = st.slot(s.code)
            ss.status, ss.value, ss.asked, ss.tap_only = "open", None, True, True
            ss.attempts = ss.off_topic_streak = 0
            st.unknown_slots.remove(s.code)
        st.nudging, st.state = True, "CONVERSATION"
        with _tracer.start_as_current_span("conversation.nudge") as span:
            span.set_attribute("cg.nudge.slots", len(reopen))
        first = self._next_slot(st)
        assert first is not None
        st.current_slot = first.code
        st.current_text, st.current_source = first.text(st.stage or ""), "standard"
        return st

    # ------------------------------------------------------------------ confirmation round

    def _idea_choices(self, st: ConversationState) -> list[tuple[str, str]]:
        value = st.slot(sl.IDEA_SLOT).value
        ids = value.get("matched_career_ids") if isinstance(value, dict) else None
        out: list[tuple[str, str]] = []
        for cid in ids or []:
            if cid in self.career_titles and all(cid != o[0] for o in out):
                out.append((str(cid), self.career_titles[cid]))
        return out[:3]

    def confirm(
        self,
        current: ConversationState,
        *,
        edits: Sequence[tuple[str, Any]],
        idea_career_id: str | None,
        done: bool,
    ) -> ConversationState:
        """One round of tap edits, the idea choice and the final "done" (FR-19, FR-20). Nothing
        is saved unless the whole request is valid. Edits never count toward the 12 questions."""
        if current.state != "CONFIRMATION":
            raise ApiError(409, "STATE_CONFLICT")
        st = current.copy()
        st.messages = []
        with _tracer.start_as_current_span("conversation.confirm") as span:
            editable = {
                s.code for s in self.catalogue.applicable(st.stage or "studying_12th")
                if s.input != "text" and st.slot(s.code).status == "filled"
            }  # fmt: skip
            for i, (code, value) in enumerate(edits):
                if code not in editable:
                    raise _invalid(f"edits.{i}.slot")
                slot = self.catalogue_slot(code)
                try:
                    clean = self._validate_tap(st, slot, value)
                except ApiError:
                    raise _invalid(f"edits.{i}.value") from None
                self._save(st, slot, clean)
                st.corrections.append({"slot": code, "value": clean})
            if idea_career_id is not None:
                if idea_career_id != "none" and idea_career_id not in dict(st.idea_choices):
                    raise _invalid("idea_career_id")
                st.idea_choice = idea_career_id
            if done:
                st.profile_confirmed, st.state = True, "QUIZ"
                st.current_slot, st.current_text, st.current_source = None, None, None
            span.set_attribute("cg.edits", len(edits))
            span.set_attribute("cg.done", done)
        return st

    # ------------------------------------------------------------------ distress pause

    def on_get(self, current: ConversationState) -> ConversationState:
        """A fresh GET /sessions/me arms "continue" after a self_harm pause (C3)."""
        if current.state == "PAUSED_DISTRESS" and current.distress_level == "self_harm":
            st = current.copy()
            st.resume_armed = True
            return st
        return current

    def distress_resume(
        self,
        current: ConversationState,
        choice: Literal["continue", "start_fresh", "later"],
        now: datetime | None = None,
    ) -> ConversationState:
        if current.state != "PAUSED_DISTRESS":
            raise ApiError(409, "STATE_CONFLICT")
        if choice == "start_fresh":
            raise StartFresh
        st = current.copy()
        st.messages = []
        if choice == "later":
            st.resume_armed = False
            return st
        if st.distress_level == "self_harm" and not st.resume_armed:
            raise ApiError(409, "STATE_CONFLICT")
        st.state = st.paused_from or "CONVERSATION"
        st.paused_from, st.distress_level, st.resume_armed = None, None, False
        if now is not None and st.state == "CONVERSATION":
            st.last_turn_at = now  # time on the distress screen is not conversation time
        return st  # back to the same question, same wording, nothing re-counted

    # ------------------------------------------------------------------ the view

    def step(self, st: ConversationState) -> Step:
        if st.state == "PAUSED_DISTRESS":
            return self._distress_step(st)
        if st.state in ("NEW", "STAGE"):
            return Step(
                kind="question",
                slot=sl.STAGE_SLOT,
                text=sl.STAGE_TEXT,
                wording_source="standard",
                options=list(self.catalogue.stage_options(st.release)),
                allow_text=False,
                allow_skip=False,
                attempt=0,
            )
        if st.state == "CLARITY_BEFORE":
            return Step(
                kind="clarity",
                slot=sl.CLARITY_SLOT,
                text=sl.CLARITY_TEXT,
                wording_source="standard",
                options=list(sl.CLARITY_OPTIONS),
                allow_text=False,
                allow_skip=True,
            )
        if st.state == "CONVERSATION" and st.current_slot:
            slot = self.catalogue_slot(st.current_slot)
            ss = st.slot(slot.code)
            options = list(self._options(st, slot))
            if self._not_sure_offered(st, slot):
                options.append(Option(value=sl.NOT_SURE, label=sl.NOT_SURE_LABEL))
            return Step(
                kind="question",
                slot=slot.code,
                text=st.current_text or slot.text(st.stage or ""),
                wording_source=st.current_source or "standard",
                options=options,
                multi=slot.input == "multi" or None,
                max_select=slot.max_select if slot.input == "multi" else None,
                allow_text=self._allows_text(st, slot),
                allow_skip=slot.optional,
                attempt=ss.attempts,
            )
        if st.state == "CONFIRMATION":
            return Step(
                kind="confirmation",
                summary=self._summary(st),
                idea_choices=[Option(value=c, label=t) for c, t in st.idea_choices],
            )
        if st.state == "BUILDING":
            return Step(kind="building")
        return Step(kind="question")

    def messages(self, st: ConversationState) -> list[BotMessage]:
        return [BotMessage.model_validate(m) for m in st.messages]

    def _distress_step(self, st: ConversationState) -> Step:
        level = st.distress_level or "self_harm"
        message, helpline = self.distress_copy.get(level, (None, None))
        if level == "self_harm" and st.resume_armed:
            choices = ["continue", "start_fresh", "later"]
            return Step(
                kind="welcome_back",
                text="Welcome back. Continue?",
                distress=Distress(level=level, message=message, helpline_block=helpline,
                                  choices=choices),
            )  # fmt: skip
        choices = ["later"] if level == "self_harm" else ["continue", "later"]
        return Step(
            kind="distress",
            distress=Distress(level=level, message=message, helpline_block=helpline,
                              choices=choices),
        )  # fmt: skip

    def _summary(self, st: ConversationState) -> list[SummaryItem]:
        """A plain read-back of the filled slots (edits and highlights come with BE11)."""
        items: list[SummaryItem] = []
        assert st.stage is not None
        for s in self.catalogue.applicable(st.stage):
            ss = st.slot(s.code)
            if ss.status != "filled":
                continue
            labels = {o.value: o.label for o in self._options(st, s)}
            items.append(
                SummaryItem(slot=s.code, label=s.label, value_label=_label(ss.value, labels),
                            editable=s.input != "text")
            )  # fmt: skip
        return items

    # ------------------------------------------------------------------ helpers

    def catalogue_slot(self, code: str) -> Slot:
        for s in self.catalogue.slots:
            if s.code == code:
                return s
        raise KeyError(code)

    def _options(self, st: ConversationState, slot: Slot) -> Sequence[Option]:
        return self.catalogue.options(slot, st.stage or "studying_12th", st.profile())

    def _slot_doc(self, st: ConversationState, slot: Slot) -> dict[str, Any]:
        values = [o.value for o in self._options(st, slot)]
        if slot.input == "text":
            values = ["<free_text>", *values]
        return {"slot": slot.code, "values": values}


def _has_idea(st: ConversationState) -> bool:
    """C4/C5 apply only when C3 gave an idea; "Not sure yet" or unknown skips them (FR-13)."""
    idea = st.slot(sl.IDEA_SLOT)
    return idea.status == "filled" and isinstance(idea.value, dict) and bool(idea.value.get("text"))


def _label(value: Any, labels: Mapping[str, str]) -> str:
    if isinstance(value, dict):
        return str(value.get("text") or "")
    if isinstance(value, list):
        return ", ".join(labels.get(v, v) for v in value)
    return labels.get(str(value), str(value))


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _invalid(path: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", {"fields": [{"path": path, "type": "not_allowed"}]})


def _msg(kind: str, text: str, source: str) -> dict[str, str]:
    return {"kind": kind, "text": text, "source": source}


__all__ = ["Controller", "StartFresh", "Strings"]
