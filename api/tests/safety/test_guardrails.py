"""Output guardrails (§11.1, ai-call-design §4 step 3, §7) and AC-68."""

from __future__ import annotations

import pytest

from app.safety import guardrails as G
from app.safety.guardrails import EXAM_DATES_LINE, GuardrailRules


@pytest.fixture(scope="module")
def rules(banned: tuple[str, ...], exam_names: tuple[str, ...]) -> GuardrailRules:
    return GuardrailRules(banned_phrases=banned, exam_names=exam_names)


# ---- AC-68: a banned phrase is never passed through ----


def test_ac68_every_kb_banned_phrase_is_caught(
    banned: tuple[str, ...], rules: GuardrailRules
) -> None:
    assert len(banned) == 41
    for p in banned:
        text = f"Nursing is a good path. {p.capitalize()} here. Talk to your teacher."
        assert G.banned_hits(text, banned), p
        assert G.safe_or_none(text, rules, container_ids=()) is None, p


@pytest.mark.parametrize(
    "text",
    [
        "This is the BEST CAREER for you.",
        "This is the best  career for you.",  # extra space
        "You can’t do this.",  # curly apostrophe
        "You can`t do this.",
        "Placement is guaranteed!",
        "(sure-shot) path",
    ],
)
def test_banned_variants(text: str, rules: GuardrailRules) -> None:
    assert G.banned_hits(text, rules.banned_phrases)


@pytest.mark.parametrize(
    "text",
    [
        "Nurses care for patients in hospitals and clinics.",
        "Ask a teacher about the subjects you need.",
        "This path can take a few years of study.",
        "Talk it over with your family.",
        EXAM_DATES_LINE,
    ],
)
def test_ordinary_report_text_passes(text: str, rules: GuardrailRules) -> None:
    assert G.check_output(text, rules, container_ids=()) == []
    assert G.safe_or_none(text, rules, container_ids=()) == text


def test_banned_phrase_is_whole_words_only(rules: GuardrailRules) -> None:
    assert G.banned_hits("Castell is a name, unreligious is a word.", rules.banned_phrases) == []
    assert G.banned_hits("Your caste does not matter.", rules.banned_phrases) == ["caste"]


# ---- no-number check ----


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("The exam is in May 2027.", "number"),
        ("Apply by 15 March.", "number"),
        ("Apply by March 15.", "number"),
        ("Last day 15/03/2027.", "number"),
        ("Fees are about ₹50,000.", "number"),
        ("Fees are Rs. 50000.", "number"),
        ("Fees are Rs 5 lakhs.", "number"),
        ("It costs 2 lakh.", "number"),
        ("Salary can be 6 LPA.", "number"),
        ("90% of students pass.", "number"),
        ("You need 180 marks.", "number"),
        ("You need marks above 180.", "number"),
        ("A rank of 5000 is enough.", "number"),
        ("The cut-off was 195.5.", "number"),
        ("Try for IIT or NIT.", "college"),
        ("AIIMS is hard to get.", "college"),
        ("Anna University runs TNEA.", "college"),
        ("Read more at https://neet.nta.nic.in", "link"),
        ("See nta.ac.in for details.", "link"),
        ("<b>Nurse</b>", "link"),
        ("[Click](http://x.y)", "link"),
    ],
)
def test_no_number_check(text: str, code: str) -> None:
    v = G.number_violations(text)
    assert code in {x.code for x in v}, (text, v)


@pytest.mark.parametrize(
    "text",
    [
        "Study for 4 years after Class 12.",
        "Finish 12th with Physics, Chemistry and Biology.",
        "Up to 3 other options are shown.",
        "Units and digits are fine in maths.",  # "Unit" is not "NIT"
    ],
)
def test_no_number_check_lets_plain_counts_through(text: str) -> None:
    assert G.number_violations(text) == []


# ---- KB-ID check ----


def test_kb_id_check() -> None:
    assert G.kb_id_violations(["CA_NURSE", "EX_NEET_UG"], {"CA_NURSE", "EX_NEET_UG"}) == []
    v = G.kb_id_violations(["CA_NURSE", "CO_BTECH"], {"CA_NURSE"})
    assert [str(x) for x in v] == ["kb_id:CO_BTECH"]


def test_kb_title_check_finds_titles_outside_the_container() -> None:
    index = {
        "Nurse": "CA_NURSE",
        "Doctor": "CA_DOCTOR",
        "Company secretary": "CA_COMPANY_SEC",
        "Secretary": "CA_SEC",
    }
    ok = "You could become a nurse. A company secretary is another path."
    assert G.kb_title_violations(ok, index, {"CA_NURSE", "CA_COMPANY_SEC"}) == []
    bad = "You could become a doctor."
    assert [str(x) for x in G.kb_title_violations(bad, index, {"CA_NURSE"})] == [
        "kb_title:CA_DOCTOR:Doctor"
    ]


def test_check_output_runs_id_and_title_checks_when_given_a_container(
    rules: GuardrailRules,
) -> None:
    r = GuardrailRules(banned_phrases=rules.banned_phrases, title_index={"Doctor": "CA_DOCTOR"})
    v = G.check_output(
        "A doctor helps people.", r, ids_used=["CA_DOCTOR", "CA_X"], container_ids={"CA_NURSE"}
    )
    assert {x.code for x in v} == {"kb_id", "kb_title"}


# ---- word / length budget ----


def test_word_and_char_budget(rules: GuardrailRules) -> None:
    text = "one two three four five six"
    assert G.word_count(text) == 6
    assert G.word_count("You can’t-stop B.Sc. Nursing") == 5
    assert [x.code for x in G.check_output(text, rules, max_words=5, container_ids=())] == ["words"]
    assert [x.code for x in G.check_output(text, rules, max_chars=10, container_ids=())] == [
        "chars"
    ]
    assert G.check_output(text, rules, max_words=6, max_chars=27, container_ids=()) == []


# ---- the exam dates line ----


def test_exam_line_inserted_after_every_exam_sentence(rules: GuardrailRules) -> None:
    text = "Write NEET after 12th. Then study MBBS. You may also try JEE Main"
    out = G.insert_exam_dates_line(text, rules.exam_names)
    assert out == (
        f"Write NEET after 12th. {EXAM_DATES_LINE} Then study MBBS. "
        f"You may also try JEE Main. {EXAM_DATES_LINE}"
    )
    assert G.exam_line_violations(out, rules.exam_names) == []
    assert G.check_output(out, rules, container_ids=()) == []
    # idempotent
    assert G.insert_exam_dates_line(out, rules.exam_names) == out


def test_exam_line_already_at_the_end_is_not_repeated(rules: GuardrailRules) -> None:
    text = f"Prepare for NEET. It tests Biology. {EXAM_DATES_LINE}"
    out = G.insert_exam_dates_line(text, rules.exam_names)
    assert out == f"Prepare for NEET. {EXAM_DATES_LINE} It tests Biology."
    assert G.exam_line_violations(out, rules.exam_names) == []
    # no exam named: approved text keeps its own line
    plain = f"Apply for counselling. {EXAM_DATES_LINE}"
    assert G.insert_exam_dates_line(plain, rules.exam_names) == plain


def test_missing_exam_line_is_a_violation(rules: GuardrailRules) -> None:
    v = G.check_output("Write NEET after 12th. Then study MBBS.", rules, container_ids=())
    assert [str(x) for x in v] == ["exam_line:NEET"]


def test_exam_names_are_case_sensitive(rules: GuardrailRules) -> None:
    # "CAT" the exam, not a cat.
    assert G.exam_line_violations("My cat sleeps a lot.", ("CAT",)) == []
    assert G.exam_line_violations("Write CAT after the degree.", ("CAT",)) != []


def test_text_without_exams_is_unchanged(rules: GuardrailRules) -> None:
    t = "Nurses care for patients."
    assert G.insert_exam_dates_line(t, rules.exam_names) == t
