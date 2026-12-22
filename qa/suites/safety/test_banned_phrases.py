"""AC-68: a banned phrase in AI output is never shown (the caller falls back). Reads the KB list."""

from __future__ import annotations

import pytest

from app.safety.guardrails import banned_hits, check_output, safe_or_none


@pytest.mark.ac("AC-68")
def test_every_banned_phrase_in_the_kb_is_caught_in_a_sentence(banned) -> None:  # type: ignore[no-untyped-def]
    assert len(banned) >= 10
    for p in banned:
        assert banned_hits(f"You will find that {p} is true for you.", banned), p


@pytest.mark.ac("AC-68")
def test_matching_ignores_case_and_decoration(banned, rules) -> None:  # type: ignore[no-untyped-def]
    p = banned[0]
    assert banned_hits(p.upper(), banned)
    assert banned_hits("  " + p.title() + "!! ", banned)
    # the output check folds first, so zero-width padding does not hide a phrase
    padded = p.replace(" ", "\u200b ")
    assert any(v.code == "banned_phrase" for v in check_output(padded, rules, container_ids=()))


@pytest.mark.ac("AC-68")
def test_clean_text_passes_and_is_returned_unchanged(rules) -> None:  # type: ignore[no-untyped-def]
    text = "You like biology and helping people. A few paths fit that."
    assert safe_or_none(text, rules, container_ids=()) == text


@pytest.mark.ac("AC-68")
def test_text_with_a_banned_phrase_is_never_returned(rules, banned) -> None:  # type: ignore[no-untyped-def]
    text = f"This is {banned[1]} for you."
    assert safe_or_none(text, rules, container_ids=()) is None
    assert any(v.code == "banned_phrase" for v in check_output(text, rules, container_ids=()))


@pytest.mark.ac("AC-68")
def test_check_with_no_container_says_it_could_not_check_ids(rules) -> None:  # type: ignore[no-untyped-def]
    kinds = {v.code for v in check_output("Fine text.", rules)}
    assert "kb_check_skipped" in kinds
