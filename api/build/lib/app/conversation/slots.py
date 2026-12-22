"""Slot catalogue and QF-9 priority (tech spec §6.1, FR-10, FR-12, FR-13, FR-18).

One `Slot` per profile field the conversation can ask. `CATALOGUE` is in QF-9 priority order,
highest first, so "the next slot" is the first one that applies and is still open.

Counting (spec §6.1, "maximum questions per stage: stage 1 = 11, stages 2-4 = 12"):
* C1 (`stage`) is question 1.
* A slot with `follows` set is the second part of the question before it (S1-2 liked/hard, S4-4
  experience/skills). It is shown straight after its lead slot and is not counted again.
* The clarity tap (FR-11) is not a slot and never counts.

Standard wordings and option labels follow the approved prototype (`prototype/index.html`, `Q`).
They are the fallback for every AI-worded question (FR-15, ADR-0005).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from app.session.views import Option

Stage = Literal["studying_12th", "finished_12th", "college_1_3", "final_year"]
Input = Literal["buttons", "multi", "text"]

STAGE_NUM: Final[Mapping[str, int]] = {
    "studying_12th": 1,
    "finished_12th": 2,
    "college_1_3": 3,
    "final_year": 4,
}
STAGES_BY_RELEASE: Final[Mapping[str, tuple[str, ...]]] = {
    "R1": ("studying_12th", "finished_12th"),
    "R2": ("studying_12th", "finished_12th", "college_1_3", "final_year"),
}
STAGE_LABELS: Final[Mapping[str, str]] = {
    "studying_12th": "Studying 12th",
    "finished_12th": "Finished 12th",
    "college_1_3": "College, 1st to 3rd year",
    "final_year": "Final year",
}
# "graduated" is a reserved value that is never offered in any release (FR-10, A-3).
HIDDEN_STAGES: Final = frozenset({"graduated"})

UNKNOWN: Final = "unknown"
NOT_SURE: Final = "not_sure"
NOT_SURE_LABEL: Final = "Not sure"
STAGE_SLOT: Final = "stage"
CLARITY_SLOT: Final = "clarity_before"
IDEA_SLOT: Final = "idea"


def _o(*pairs: tuple[str, str]) -> tuple[Option, ...]:
    return tuple(Option(value=v, label=lab) for v, lab in pairs)


CLARITY_OPTIONS: Final = _o(*((str(i), str(i)) for i in range(1, 6)))
CLARITY_TEXT: Final = (
    "Quick one: how clear are you about your next step right now? "
    "1 means not clear, 5 means very clear. You can skip."
)
STAGE_TEXT: Final = "Hi. First, where are you right now in your studies?"

_EXAMS_12: Final = _o(
    ("EX_NEET_UG", "NEET"),
    ("EX_JEE", "JEE"),
    ("EX_CUET", "CUET"),
    ("EX_CA_FOUNDATION", "CA Foundation"),
    ("EX_CLAT", "CLAT"),
    ("EX_NDA", "NDA"),
    ("no_exam_12th_marks", "No exam, admission by 12th marks"),
    ("other", "Other"),
    ("none", "None"),
    ("not_sure", "Not sure"),
)
_PLAN: Final = _o(
    ("job", "Job"),
    ("masters", "Master’s"),
    ("govt_exam", "Government exam"),
    ("own_business", "Own business"),
    ("not_sure", "Not sure yet"),
)
_EXPERIENCE: Final = _o(
    ("internship", "Internship"),
    ("project", "Project"),
    ("club", "Club"),
    ("part_time_job", "Part-time job"),
    ("online_course", "Online course"),
    ("nothing_yet", "Nothing yet"),
)
_SKILLS: Final = _o(
    ("coding", "Coding"),
    ("excel", "Excel/spreadsheets"),
    ("writing", "Writing"),
    ("speaking", "Speaking"),
    ("design", "Design"),
    ("lab_work", "Lab work"),
    ("selling", "Selling"),
    ("teaching", "Teaching"),
    ("accounts_tally", "Accounts/Tally"),
    ("data_analysis", "Data analysis"),
    ("organising_events", "Organising events"),
    ("languages", "Languages"),
)
_EARN: Final = _o(
    ("quickly", "Yes, quickly"), ("few_years_ok", "In a few years is fine"),
    ("not_a_worry", "Not a worry"),
)  # fmt: skip
_EARN_4: Final = _o(
    ("quickly", "Right away"), ("few_years_ok", "Within a year"), ("not_a_worry", "Can wait"),
)  # fmt: skip

Wording = str | Callable[[str], str]
"""A fixed wording, or one that depends on the stage code."""


@dataclass(frozen=True)
class Slot:
    code: str
    label: str
    stages: frozenset[int]
    wording: Wording
    options: Mapping[int, tuple[Option, ...]] | tuple[Option, ...] = ()
    """Allowed codes with labels; per stage number when they differ. Empty → from `OptionSource`."""
    input: Input = "buttons"
    optional: bool = True
    """Skip button and `unknown` allowed (FR-18). Stage and group/degree are required (PR-1)."""
    max_select: int | None = None
    needs_idea: bool = False
    """C4/C5: only when C3 gave an idea (FR-13)."""
    follows: str | None = None
    """The second part of the question `follows` (not counted again)."""

    def applies(self, stage_num: int) -> bool:
        return stage_num in self.stages

    def text(self, stage: str) -> str:
        return self.wording(stage) if callable(self.wording) else self.wording

    def static_options(self, stage_num: int) -> tuple[Option, ...]:
        if isinstance(self.options, Mapping):
            return self.options.get(stage_num, ())
        return self.options


def _by_stage(s12: str, s2: str | None = None, s3: str | None = None) -> Callable[[str], str]:
    def word(stage: str) -> str:
        n = STAGE_NUM[stage]
        if n == 1:
            return s12
        if n == 2 and s2 is not None:
            return s2
        return s3 if (n >= 3 and s3 is not None) else (s2 or s12)

    return word


ALL: Final = frozenset({1, 2, 3, 4})

CATALOGUE: Final[tuple[Slot, ...]] = (
    Slot(
        "education.group", "12th group", frozenset({1, 2}),
        "Which group are you studying (or did you study) in 12th?",
        _o(
            ("maths_bio", "Maths–Biology"), ("maths_cs", "Maths–Computer Science"),
            ("pure_sci_bio", "Pure Science (Biology, no Maths)"), ("commerce", "Commerce"),
            ("arts", "Arts"), ("vocational", "Vocational"), ("other", "Other"),
        ),
        optional=False,
    ),
    Slot(
        "education.degree", "Degree", frozenset({3, 4}),
        "Which degree and main subject are you doing?", optional=False,
    ),
    Slot(
        IDEA_SLOT, "Career idea", ALL,
        "Do you already have a career in mind? It’s fine if not.",
        _o((NOT_SURE, "Not sure yet")), input="text",
    ),
    Slot(
        "education.year", "Year", frozenset({3}), "Which year are you in?",
        _o(("1", "1st"), ("2", "2nd"), ("3", "3rd")), optional=False,
    ),
    Slot(
        "education.marks_band", "Marks", frozenset({1, 2}),
        _by_stage(
            "Roughly what marks are you getting, or expecting?", "What marks did you get in 12th?"
        ),
        _o(("below_60", "Below 60"), ("60_75", "60–75"), ("75_90", "75–90"),
           ("above_90", "Above 90")),
    ),
    Slot(
        "education.score_band", "CGPA / score", frozenset({3}),
        "Roughly what is your CGPA or percentage?",
        _o(("below_60", "Below 6.0 or 60"), ("60_75", "6.0–7.5 or 60–75"),
           ("above_75", "Above 7.5 or 75")),
    ),
    Slot(
        "idea.source", "Why this idea", ALL, "What made you think of this?",
        _o(("own_interest", "My own interest"), ("family", "Family suggested"),
           ("friends", "Friends"), ("teacher", "Teacher"), ("media", "Film or social media"),
           ("salary", "Good salary")),
        needs_idea=True,
    ),
    Slot(
        "idea.confidence", "How sure (1–5)", ALL, "How sure are you about it, from 1 to 5?",
        _o(*((str(i), str(i)) for i in range(1, 6))), needs_idea=True,
    ),
    Slot(
        "subjects.liked", "Subjects you enjoy", frozenset({1, 2, 3}),
        _by_stage(
            "Which subjects do you enjoy most, and which feel hardest?",
            "Which subjects did you enjoy most, and which felt hardest?",
            "Which subjects in your course do you enjoy most, and which least?",
        ),
        input="multi", max_select=2,
    ),
    Slot(
        "subjects.hard", "Hardest subjects", frozenset({1, 2, 3}),
        "And which feel hardest? Pick up to 2.", input="multi", max_select=2,
        follows="subjects.liked",
    ),
    Slot(
        "exams.planned", "Exams", frozenset({1, 4}),
        _by_stage(
            "Are you planning to write any entrance exams? Pick any.",
            s3="Are you preparing for any exams? Pick any.",
        ),
        {
            1: _EXAMS_12,
            4: _o(("EX_CAT", "CAT"), ("EX_GATE", "GATE"), ("EX_TANCET", "TANCET"),
                  ("EX_TNPSC", "TNPSC"), ("EX_UPSC", "UPSC"), ("EX_IBPS", "Banking (IBPS)"),
                  ("other", "Other"), ("none", "None")),
        },
        input="multi", max_select=3,
    ),
    Slot(
        "exams.written", "Exams written", frozenset({2}),
        "Did you write any entrance exams? Pick any.", _EXAMS_12, input="multi", max_select=3,
    ),
    Slot(
        "plan_after_degree", "After your degree", frozenset({3, 4}),
        _by_stage("", s3="After your degree, what are you leaning towards?"), _PLAN,
    ),
    Slot(
        "worries", "Worries", ALL,
        "What worries you most about choosing a career? Pick up to 2.",
        _o(("marks", "Marks"), ("money_fees", "Money or fees"),
           ("family_expectations", "Family expectations"),
           ("dont_know_options", "Don’t know my options"),
           ("competition", "Too much competition"), ("near_home", "Staying near home"),
           ("other", "Other")),
        input="multi", max_select=2,
    ),
    Slot(
        "constraints.study_years", "Years of study", frozenset({1, 2}),
        _by_stage(
            "How many years of study after 12th are you ready for?",
            "How many years of study are you ready for?",
        ),
        _o(("3", "3"), ("4_5", "4 to 5"), ("6_plus", "6 or more")),
    ),
    Slot(
        "constraints.earn_soon", "Earning soon", frozenset({1, 2, 4}),
        _by_stage(
            "Do you need to start earning soon after college?",
            s3="How soon do you need to start earning?",
        ),
        {1: _EARN, 2: _EARN, 4: _EARN_4},
    ),
    Slot(
        "experience", "Done outside class", frozenset({3, 4}),
        _by_stage(
            "", s3="What have you done outside class so far? Pick any.",
        ),
        _EXPERIENCE, input="multi", max_select=3,
    ),
    Slot(
        "skills_self", "Skills", frozenset({3, 4}),
        "Which skills do you feel confident about? Pick any.", _SKILLS, input="multi",
        max_select=3,
    ),
    Slot(
        "placement.status", "Placements", frozenset({4}), "Where are you with placements?",
        _o(("not_started", "Not started"), ("applying", "Applying"),
           ("have_offer", "Have an offer"), ("not_in_placements", "Not in placements")),
    ),
    Slot(
        "admission.status", "Admission", frozenset({2}),
        "Have you applied anywhere or got a seat yet?",
        _o(("not_yet", "Not yet"), ("applied", "Applied"), ("got_seat", "Got a seat")),
    ),
    Slot(
        "goal.roles_text", "Job roles", frozenset({4}),
        "Any job roles you’re aiming for? You can skip this.", input="text",
    ),
)  # fmt: skip

BY_CODE: Final[Mapping[str, Slot]] = {s.code: s for s in CATALOGUE}

# S4-4 is one question that fills two slots (stage 4 only). Stage 3 asks them separately.
FOLLOWS_BY_STAGE: Final[Mapping[tuple[int, str], str]] = {(4, "skills_self"): "experience"}


def follows(slot: Slot, stage_num: int) -> str | None:
    return FOLLOWS_BY_STAGE.get((stage_num, slot.code), slot.follows)


OptionSource = Callable[[str, str, Mapping[str, object]], Sequence[Option]]
"""`(slot, stage, profile) → options` for slots whose list lives in the KB (`degrees`,
`group_subjects` / `degree_subjects`). The KB read service provides it in the app."""


def no_kb_options(slot: str, stage: str, profile: Mapping[str, object]) -> Sequence[Option]:
    """Used when no KB source is wired: degree → Other only; subjects → None only."""
    if slot == "education.degree":
        return _o(("other", "Other"))
    if slot.startswith("subjects."):
        return _o(("none", "None"))
    return ()


@dataclass(frozen=True)
class Catalogue:
    slots: tuple[Slot, ...] = CATALOGUE
    kb_options: OptionSource = field(default=no_kb_options)

    def stage_options(self, release: str) -> tuple[Option, ...]:
        """C1 buttons for this release; "graduated" never appears (AC-10)."""
        return tuple(
            Option(value=s, label=STAGE_LABELS[s])
            for s in STAGES_BY_RELEASE[release]
            if s not in HIDDEN_STAGES
        )

    def options(self, slot: Slot, stage: str, profile: Mapping[str, object]) -> list[Option]:
        n = STAGE_NUM[stage]
        found = list(slot.static_options(n)) or list(self.kb_options(slot.code, stage, profile))
        return found

    def applicable(self, stage: str) -> list[Slot]:
        n = STAGE_NUM[stage]
        return [s for s in self.slots if s.applies(n)]
