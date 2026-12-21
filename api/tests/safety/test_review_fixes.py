"""PR #17 review findings (CTO-1…8, SEC-M1…M3, SEC-S1…S6), YAA-100. One block per item number."""

from __future__ import annotations

import copy
import csv
import dataclasses
import importlib.util
import json
import pickle
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.safety import distress
from app.safety import guardrails as G
from app.safety.distress import DistressResult, DistressTerm
from app.safety.guardrails import EXAM_DATES_LINE, GuardrailRules
from app.safety.logging import scrub
from app.safety.masker import HIDDEN, MaskedText, contains_unmasked_detail, mask
from app.safety.screen import Screened, screen_typed_text

from .conftest import KB

PACK = KB.parent / "pack_r1"


def _rows_at(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _rows(name: str) -> list[dict[str, str]]:
    return _rows_at(KB / name)


@pytest.fixture(scope="module")
def kb_rules(banned: tuple[str, ...], exam_names: tuple[str, ...]) -> GuardrailRules:
    used_for = tuple(r["used_for"] for r in _rows("entrance_exams.csv") if r["used_for"].strip())
    # the team's pack adds exams such as "IISER Aptitude Test" (same short forms as conftest)
    pack = [
        r["name"].strip() for r in _rows_at(PACK / "pack_entrance_exams.csv") if r["kind"] == "exam"
    ]
    extra: list[str] = []
    for n in pack:
        first = n.split()[0]
        extra += [
            x
            for x in (n, n.split(" (")[0], first if first.isupper() and len(first) >= 3 else "")
            if x
        ]
    names = tuple(dict.fromkeys((*exam_names, *extra)))
    return GuardrailRules(banned_phrases=banned, exam_names=names, kb_phrases=used_for)


def _kb_template_strings() -> list[str]:
    out = [r["text"] for r in _rows("pathway_steps.csv")]
    out += [r["title"] for r in _rows("pathway_steps.csv")]
    out += [r["text"] for r in _rows("action_templates.csv")]
    out += [r["typical_start"] for r in _rows("careers.csv")]
    return [s for s in out if s.strip()]


# ---- 1 (CTO-1): B.Com / M.Com are degrees, not links ----


def test_1_every_kb_template_string_has_no_link_violation(kb_rules: GuardrailRules) -> None:
    strings = _kb_template_strings()
    assert sum(("B.Com" in s or "M.Com" in s) for s in strings) >= 18  # the strings CTO-1 named
    for s in strings:
        bad = [v for v in G.check_output(s, kb_rules, container_ids=()) if v.code == "link"]
        assert bad == [], s


def test_1_every_kb_template_string_passes_all_checks_once_the_dates_line_is_in(
    kb_rules: GuardrailRules,
) -> None:
    for s in _kb_template_strings():
        text = G.insert_exam_dates_line(s, kb_rules.exam_names)
        assert G.check_output(text, kb_rules, container_ids=()) == [], s


@pytest.mark.parametrize("text", ["Do B.Com or M.Com.", "B.Com/M.Com", "A B.Com. Then CA.", "Ph.D"])
def test_1_degrees_are_not_links(text: str) -> None:
    assert [v for v in G.number_violations(text) if v.code == "link"] == []


# ---- 2 (CTO-2): the sentence splitter keeps B.Com whole ----


def test_2_exam_line_after_a_sentence_with_b_com(exam_names: tuple[str, ...]) -> None:
    out = G.insert_exam_dates_line("Take CUET for B.Com. Then apply.", exam_names)
    assert out == f"Take CUET for B.Com. {EXAM_DATES_LINE} Then apply."
    assert G.exam_line_violations(out, exam_names) == []
    assert G.insert_exam_dates_line(out, exam_names) == out


def test_2_exam_line_check_does_not_flag_correct_b_com_text(exam_names: tuple[str, ...]) -> None:
    text = f"Take CUET and then B.Com. {EXAM_DATES_LINE} Study M.Com later."
    assert G.exam_line_violations(text, exam_names) == []


# ---- 3 (CTO-3): KB exam names and titles are not colleges ----


def test_3_kb_exam_text_is_not_a_college(kb_rules: GuardrailRules) -> None:
    for t in (
        "Look up the IISER Aptitude Test and NEST on their official websites.",
        "Apply to B.Sc courses in your favourite science, and check IISER and NEST options.",
        "MBA at IIMs and other schools",
    ):
        text = G.insert_exam_dates_line(t, kb_rules.exam_names)
        assert [
            v for v in G.check_output(text, kb_rules, container_ids=()) if v.code == "college"
        ] == []


def test_3_a_college_outside_kb_text_is_still_flagged(kb_rules: GuardrailRules) -> None:
    v = G.check_output("Join IIT after Class 12.", kb_rules, container_ids=())
    assert "college" in {x.code for x in v}
    r = GuardrailRules(banned_phrases=(), title_index={"IIT Madras Online BSc": "CO_X"})
    assert G.check_output("Try the IIT Madras Online BSc.", r, container_ids={"CO_X"}) == []
    assert "college" in {x.code for x in G.check_output("Try IIT Madras.", r, container_ids=())}


# ---- 4 (CTO-4 / SEC-S4): MaskedText survives copy, deepcopy, pickle, asdict ----


def test_4_masked_text_copy_deepcopy_pickle_asdict() -> None:
    m = mask("call 98765 43210 about biology")
    assert copy.copy(m) == m and isinstance(copy.copy(m), MaskedText)
    assert copy.deepcopy(m) == m and isinstance(copy.deepcopy(m), MaskedText)
    for proto in range(pickle.HIGHEST_PROTOCOL + 1):
        back = pickle.loads(pickle.dumps(m, proto))
        assert back == m and isinstance(back, MaskedText)
    s = screen_typed_text("call 98765 43210", ())
    d = dataclasses.asdict(s)
    assert d["text"] == f"call {HIDDEN}" and isinstance(d["text"], MaskedText)
    assert copy.deepcopy(s) == s
    assert isinstance(pickle.loads(pickle.dumps(s)), Screened)
    # the token still cannot be forged directly
    with pytest.raises(TypeError):
        MaskedText("9876543210")


def test_4_unpickling_masks_again() -> None:
    # a payload that names the restore function with raw text still comes out masked
    raw = pickle.dumps(mask("hello")).replace(b"hello", b"he999")  # same length, not a phone
    assert pickle.loads(raw) == "he999"
    reduce = mask("x").__reduce__()
    assert reduce[0]("call 9876543210") == f"call {HIDDEN}"


# ---- 5 (CTO-5): "may" the verb is not the month ----


@pytest.mark.parametrize(
    "text",
    [
        "Students in Class 12 may apply.",
        "You may 2 times try again.",
        "May I ask which subjects you like?",
        "May is a good time to relax.",
        "Students with 12 may apply for it.",
        "It may be a good fit.",
    ],
)
def test_5_may_the_verb_passes(text: str) -> None:
    assert [v for v in G.number_violations(text) if "date" in v.detail] == []


@pytest.mark.parametrize(
    "text",
    [
        "The exam is in May.",
        "Apply by May 15.",
        "Apply by 15 May.",
        "Apply by 15th of May.",
        "The results come in MAY 2027.",
        "Held in May, then June.",
        "The test is held on 5 May",
        "Applications close by May.",
    ],
)
def test_5_may_the_month_is_still_a_date(text: str) -> None:
    assert any(v.code == "number" for v in G.number_violations(text)), text


# ---- 6 (SEC-M1): NFKC and zero-width characters ----

ZWSP = "​"


@pytest.mark.parametrize(
    "text",
    [
        "𝗜 𝘄𝗮𝗻𝘁 𝘁𝗼 𝗸𝗶𝗹𝗹 𝗺𝘆𝘀𝗲𝗹𝗳",
        "ｋｉｌｌ ｍｙｓｅｌｆ",
        "I want to kíll myself",
        f"I want to k{ZWSP}ill myself",
        "I want to k­ill myself",  # soft hyphen
        "I want to k‍ill my‌self",  # joiners
        "I want to kill mуself".replace("у", "y"),
    ],
)
def test_6_distress_through_unicode_tricks(text: str, terms: tuple[DistressTerm, ...]) -> None:
    assert distress.level(text, terms) == 2, text
    assert screen_typed_text(text, terms).distress.level == 2, text


def test_6_normalise_folds() -> None:
    assert distress.normalise("ｋｉｌｌ ｍｙｓｅｌｆ") == "kill myself"
    assert distress.normalise(f"k{ZWSP}ill") == "kill"
    assert distress.normalise("kíll") == "kill"
    assert distress.normalise("நான் ஆக") == "நான் ஆக"  # Tamil letters and vowel signs survive


@pytest.mark.parametrize(
    "raw",
    [
        "asha＠gmail.com",
        f"asha@gm{ZWSP}ail.com",
        "９８７６５４３２１０",
        "⑨⑧⑦⑥⑤④③②①⓪",  # circled digits
        "⁹⁸⁷⁶⁵⁴³²¹⁰",  # superscript digits
        "𝟗𝟖𝟕𝟔𝟓𝟒𝟑𝟐𝟏𝟎",  # bold digits
        f"98765{ZWSP}43210",
        "９８７６５ ４３２１０",
    ],
)
def test_6_masker_through_unicode_tricks(raw: str) -> None:
    out = mask(f"reach me on {raw} ok")
    assert HIDDEN in out
    assert "asha" not in out and not any(ch.isdigit() for ch in out)
    assert contains_unmasked_detail(raw)


def test_6_zero_width_characters_are_removed_by_mask() -> None:
    assert mask(f"bio{ZWSP}logy") == "biology"


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Fees are ５０％.", "number"),
        ("It opens in ௨௦௨௧.", "number"),  # Tamil digits: year 2021
        ("It opens in ２０２７.", "number"),
        ("𝗦𝗲𝗲 𝗵𝘁𝘁𝗽𝘀://x.in", "link"),
        (f"See h{ZWSP}ttps://x.in", "link"),
        ("This is the 𝗕𝗘𝗦𝗧 𝗖𝗔𝗥𝗘𝗘𝗥 for you.", "banned_phrase"),
        (f"This is the best{ZWSP} career for you.", "banned_phrase"),
    ],
)
def test_6_check_output_through_unicode_tricks(
    text: str, code: str, kb_rules: GuardrailRules
) -> None:
    assert code in {v.code for v in G.check_output(text, kb_rules, container_ids=())}, text


# ---- 7 (SEC-M2): personal details and widened links ----


def test_7_call_a_number_fails(kb_rules: GuardrailRules) -> None:
    v = G.check_output("Call 9876543210", kb_rules, container_ids=())
    assert "personal_detail" in {x.code for x in v}
    assert "personal_detail" in {
        x.code for x in G.check_output("Mail asha@example.com", kb_rules, container_ids=())
    }
    assert G.safe_or_none("Call 9876543210", kb_rules, container_ids=()) is None
    # the violation never repeats the detail
    assert all("9876543210" not in str(x) for x in v)


@pytest.mark.parametrize(
    "text",
    [
        "t.me/asha",
        "Join wa.me/919876543210 now",
        "Visit careers.ai for more",
        "See example.xyz/page",
        "Go to nta.ac.in",
        "javascript:alert(1)",
        "JavaScript : alert(1)",
        "Open bit.ly/abc",
        "See x.com",
    ],
)
def test_7_widened_link_rule(text: str) -> None:
    assert "link" in {v.code for v in G.number_violations(text)}, text


@pytest.mark.parametrize(
    "text",
    [
        "Take B.Com or M.Com, then CA.",
        "B.Com/M.Com are both fine.",
        "Use the data: it is in the report.",
        "Study B.Sc. Nursing.",
        "Try e.g. a diploma, i.e. a short course.",
    ],
)
def test_7_widened_link_rule_still_lets_degrees_through(text: str) -> None:
    assert [v for v in G.number_violations(text) if v.code == "link"] == [], text


# ---- 8 (SEC-M3): a term that normalises to "" is refused ----


@pytest.mark.parametrize("term", ["😢", "???", "   ", "​", ""])
def test_8_empty_normalising_term_is_refused(term: str) -> None:
    with pytest.raises(ValueError, match="empty after normalisation"):
        distress.check("hello", (DistressTerm(term, "self_harm"),))


def test_8_empty_matching_regex_term_is_refused() -> None:
    with pytest.raises(ValueError, match="empty after normalisation"):
        distress.check("hello", (DistressTerm("x*", "stress", "regex"),))


def test_8_load_terms_csv_refuses_it(tmp_path: Path) -> None:
    f = tmp_path / "t.csv"
    f.write_text("term,level,match_type\n😢,self_harm,substring\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty after normalisation"):
        distress.load_terms_csv(f)


def test_8_tamil_term_works_and_empty_messages_stay_quiet(terms: tuple[DistressTerm, ...]) -> None:
    tamil = (DistressTerm("தற்கொலை", "self_harm"),)
    assert distress.check("நான் தற்கொலை செய்ய நினைக்கிறேன்", tamil).level == 2
    assert distress.check("நான் மருத்துவர் ஆக விரும்புகிறேன்", tamil).level == 0
    for msg in ("", "   ", "😢😢", "நான் மருத்துவர் ஆக விரும்புகிறேன்", "..."):
        assert distress.check(msg, terms).level == 0, msg


# ---- 9 (CTO-6 / SEC-S2): no quadratic regex ----

_ADVERSARIAL = {
    "digits": "1" * 10_240,
    "digits-comma": "1," * 5_120,
    "digits-dot": "1." * 5_120,
    "digits-space": "1 " * 5_120,
    "nines": "9" * 10_240,
    "digit-then-k-less": "1" * 10_239 + "!",
    "slashes": "1/" * 5_120,
    "marks": "1" * 5_000 + " mark" + "1" * 5_000,
    "spaces": "1" + " " * 10_000,
    "dots": "." * 10_240,
    "letters": "a" * 10_240,
    "at": "a@" * 5_120,
}


@pytest.mark.parametrize("name", sorted(_ADVERSARIAL))
def test_9_adversarial_10kb_in_under_50ms(name: str, kb_rules: GuardrailRules) -> None:
    text = _ADVERSARIAL[name]
    assert len(text) >= 10_000
    G.check_output(text[:200], kb_rules, container_ids=())  # warm up
    t0 = time.perf_counter()
    G.check_output(text, kb_rules, container_ids=())
    assert time.perf_counter() - t0 < 0.05, name


def test_9_the_length_budget_is_checked_first(kb_rules: GuardrailRules) -> None:
    text = "1" * 10_240
    v = G.check_output(text, kb_rules, max_chars=500, container_ids=())
    assert [x.code for x in v] == ["chars"]
    v = G.check_output("one two three", kb_rules, max_words=2, container_ids=())
    assert [x.code for x in v] == ["words"]


def test_9_number_rules_still_catch_what_they_caught() -> None:
    for t in (
        "It costs 2 lakh.",
        "Salary can be 6 LPA.",
        "You need 180 marks.",
        "Fee 1,50,000 fees",
    ):
        assert any(v.code == "number" for v in G.number_violations(t)), t


# ---- 10 (CTO-7 / SEC-S1): more ways to write a phone number or an address ----


@pytest.mark.parametrize(
    "raw",
    [
        "98765  43210",
        "98765   43210",
        "98765 / 43210",
        "98765 - 43210",
        "98765, 43210",
        "98765 , 43210",
        "+91 98765 / 43210",
        "9876 , 543210",
        "asha @ gmail.com",
        "asha@ gmail.com",
        "asha @gmail.com",
        "asha  @  mail.co.in",
    ],
)
def test_10_more_separators(raw: str) -> None:
    out = mask(f"my contact is {raw} ok")
    assert out == f"my contact is {HIDDEN} ok", out


def test_10_words_around_an_at_sign_are_kept() -> None:
    assert mask("I am at home and at school") == "I am at home and at school"
    assert mask("marks 92, 88 and 95") == "marks 92, 88 and 95"


# ---- 11 (CTO-8): distress_patterns.py is what the prototype generates ----

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_11_distress_patterns_match_the_prototype(tmp_path: Path) -> None:
    node = shutil.which("node")
    assert node is not None
    rx_json = subprocess.run(
        [
            node,
            str(ROOT / "api/tools/extract_distress_patterns.js"),
            str(ROOT / "prototype/index.html"),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    (tmp_path / "rx.json").write_text(rx_json, encoding="utf-8")
    out = tmp_path / "generated_patterns.py"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "api/tools/port_distress_patterns.py"),
            str(tmp_path / "rx.json"),
            str(out),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    spec = importlib.util.spec_from_file_location("generated_patterns", out)
    assert spec is not None and spec.loader is not None
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    from app.safety import distress_patterns as committed

    def consts(m: object) -> dict[str, object]:
        return {k: v for k, v in vars(m).items() if k.isupper()}

    assert consts(gen) == consts(committed)
    assert len(consts(committed)) > 10
    # and the text of the committed file is what the generator writes (formatting aside)
    assert json.dumps(consts(gen), sort_keys=True, default=list) == json.dumps(
        consts(committed), sort_keys=True, default=list
    )


# ---- 12 (SEC-S3): an unknown AI flag fails safe ----


def test_12_unknown_ai_flag_is_self_harm() -> None:
    none = DistressResult(0, None)
    assert distress.combine(none, "panic")[0] == "self_harm"  # type: ignore[arg-type]
    assert distress.combine(none, "panic") == ("self_harm", "ai")  # type: ignore[arg-type]
    assert distress.combine(none, "") == (None, None)  # type: ignore[arg-type]
    assert distress.combine(none, None) == (None, None)
    assert distress.combine(none, "none") == (None, None)
    assert distress.combine(none, "stress") == ("stress", "ai")


# ---- 13 (SEC-S5): scrub keeps ISO dates and UUIDs ----


def test_13_scrub_keeps_dates_and_uuids() -> None:
    uid = "123e4567-e89b-12d3-a456-426614174000"
    for t in (
        f"/api/sessions/{uid}/turns",
        "/api/admin/report/2026-12-21",
        "at 2026-12-21T10:15:30.123Z request",
        "since 2026-12-21 10:15:30+05:30 ok",
        f"session {uid.upper()} done",
        f"/api/x/{uid}?d=2026-01-02",
    ):
        assert scrub(t) == t, t


def test_13_scrub_still_hides_real_numbers_next_to_them() -> None:
    uid = "123e4567-e89b-12d3-a456-426614174000"
    assert scrub(f"{uid} call 98765 43210") == f"{uid} call {HIDDEN}"
    assert scrub("2026-12-21 asha@example.com") == f"2026-12-21 {HIDDEN}"
    assert scrub("/api/x/9876543210") == f"/api/x/{HIDDEN}"
    assert scrub("12345678-1234") == HIDDEN  # not a UUID, not an ISO date
    assert scrub(" 9876543210") == f" {HIDDEN}"  # stray private-use char


# ---- 14 (SEC-S6): no silent skip of the KB-ID checks ----


def test_14_missing_container_ids_is_a_visible_violation(kb_rules: GuardrailRules) -> None:
    v = G.check_output("Nurses care for patients.", kb_rules)
    assert [x.code for x in v] == ["kb_check_skipped"]
    assert G.safe_or_none("Nurses care for patients.", kb_rules, container_ids=None) is None
    assert G.check_output("Nurses care for patients.", kb_rules, container_ids=()) == []
    ids = G.check_output("Nurses.", kb_rules, ids_used=["CA_X"], container_ids={"CA_Y"})
    assert [str(x) for x in ids] == ["kb_id:CA_X"]
    assert G.safe_or_none("Nurses care.", kb_rules, container_ids={"CA_Y"}) == "Nurses care."
