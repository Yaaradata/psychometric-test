"""Masker (FR-51, ADR-0009, threat model §5.1 / SEC-10) and AC-61."""

from __future__ import annotations

import json
import logging
import time

import pytest

from app.safety.masker import (
    HIDDEN,
    MASKER_VERSION,
    MaskedText,
    UnmaskedTextError,
    contains_unmasked_detail,
    mask,
    require_masked,
)

MASKED = [
    # phones
    "9876543210",
    "98765 43210",
    "98765-43210",
    "98765.43210",
    "+91 98765 43210",
    "+91-98765-43210",
    "+919876543210",
    "091 9876543210",
    "09876543210",
    "(+91) 98765 43210",
    # digit runs >= 6, also separated (Aadhaar style), and Indic / full-width digits
    "123456",
    "1234 5678 9012",
    "1234-5678-9012",
    "roll no 21345678",
    "௯௮௭௬௫௪௩௨௧௦",  # Tamil digits
    "९८७६५४३२१०",  # Devanagari
    "９８７６５４３２１０",  # full-width
    "٩٨٧٦٥٤٣٢١٠",  # Arabic-Indic
    # e-mails
    "asha@example.com",
    "Asha.K_12+cg@mail.co.in",
    "asha [at] gmail [dot] com",
    "asha(at)gmail(dot)com",
    "asha at gmail dot com",
    "asha AT yahoo DOT co DOT in",
    "asha [at] school-name.org",
    "asha@gmail",  # no top-level domain: still hidden
    # handles and social URLs
    "@asha_k",
    "follow me @asha.k12",
    "instagram.com/asha_k",
    "https://www.instagram.com/asha_k/",
    "youtube.com/@ashavlogs",
    "wa.me/919876543210",
    "t.me/asha",
    "https://example.com/page?id=42&name=asha",
]


@pytest.mark.parametrize("raw", MASKED)
def test_personal_detail_is_hidden(raw: str) -> None:
    out = mask(f"my contact is {raw} ok")
    assert HIDDEN in out
    assert out.startswith("my contact is ") and out.endswith(" ok")
    # nothing of the detail's digits or local part survives
    assert not any(ch.isdigit() for ch in out)
    assert "asha" not in out.lower()


KEPT = [
    "I got 480 out of 600 in 11th",
    "I am in Class 12 and like biology",
    "I scored 92 in maths and 88 in physics",
    "my 12th exams are in 3 months",
    "I want to do B.Sc. Nursing for 4 years",
    "my brother is 21",
    "12345",  # 5 digits
    "my email is not something I share",
    "I am at home",
    "email at school",
    "naan doctor aaganum",
    "நான் மருத்துவர் ஆக விரும்புகிறேன்",
]


@pytest.mark.parametrize("raw", KEPT)
def test_ordinary_text_is_not_masked(raw: str) -> None:
    assert mask(raw) == raw
    assert not contains_unmasked_detail(raw)


def test_lists_of_small_numbers_may_be_over_masked() -> None:
    # Accepted in the threat model: "95 96 97" reads as a 6-digit run.
    assert mask("95 96 97") == HIDDEN


def test_mask_is_idempotent_and_returns_the_token() -> None:
    m = mask("call 98765 43210 or mail a@b.co")
    assert isinstance(m, MaskedText)
    assert mask(m) is m
    assert mask(str(m)) == m
    assert m.masker_version == MASKER_VERSION == "masker@1.0"


def test_token_cannot_be_forged_and_edits_drop_it() -> None:
    with pytest.raises(TypeError):
        MaskedText("9876543210")
    m = mask("hello")
    assert not isinstance(m + " 9876543210", MaskedText)
    assert not isinstance(m.upper(), MaskedText)


def test_require_masked_refuses_raw_text_without_echoing_it() -> None:
    with pytest.raises(UnmaskedTextError) as e:
        require_masked("call 9876543210", where="ai_gateway")
    assert "9876543210" not in str(e.value)
    assert require_masked(mask("call 9876543210"), where="ai_gateway") == f"call {HIDDEN}"


def test_10kb_in_under_50ms() -> None:
    text = "I like biology 98765 43210 and asha@example.com and @asha_k. " * 170
    assert len(text) >= 10_240
    mask(text)  # warm up
    t0 = time.perf_counter()
    out = mask(text)
    assert (time.perf_counter() - t0) < 0.05
    assert "98765" not in out and "@" not in out


# ---- AC-61: a phone number → [hidden] in the AI input, the logs and the stored turn ----


def test_ac61_phone_hidden_in_ai_input_log_and_stored_turn(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.safety.logging import ERROR_LOGGER, configure_logging
    from app.safety.screen import screen_typed_text

    raw = "I want to be a nurse, call me on +91 98765 43210"
    screened = screen_typed_text(raw, ())

    # AI input: the gateway builds its JSON document only from MaskedText (ai-call-design §3).
    student_text = require_masked(screened.text, where="ai_gateway")
    ai_input = json.dumps({"job": "understand", "student_text": student_text})
    assert "98765" not in ai_input and HIDDEN in ai_input

    # Stored turn: the turn repository accepts only MaskedText.
    stored_turn = {
        "text_masked": require_masked(screened.text, where="turn"),
        "masker": MASKER_VERSION,
    }
    assert "98765" not in stored_turn["text_masked"] and HIDDEN in stored_turn["text_masked"]
    with pytest.raises(UnmaskedTextError):
        require_masked(raw, where="turn")

    # Logs: even if raw text reaches a log call by mistake, the formatter masks it.
    configure_logging()
    logging.getLogger(ERROR_LOGGER).error("typed: %s", raw)
    out = capsys.readouterr().out
    assert "98765" not in out and HIDDEN in out
