"""AC-61 (unit part): personal data is masked before AI input, logs and the stored turn."""

from __future__ import annotations

import pytest

from app.safety import masker
from app.safety.masker import HIDDEN, MaskedText, UnmaskedTextError, mask, require_masked


@pytest.mark.ac("AC-61")
@pytest.mark.parametrize(
    "raw",
    [
        "call me on 9876543210",
        "my number is +91 98765 43210",
        "98765 / 43210",
        "email asha@gmail.com please",
        "asha [at] gmail [dot] com",
        "asha at gmail dot com",
        "find me @asha_k on insta",
        "instagram.com/asha.k",
        "https://example.com/p?id=77",
        "my roll number is 20231234567",
    ],
)
def test_personal_details_are_hidden(raw: str) -> None:
    out = mask(raw)
    assert HIDDEN in out
    assert masker.contains_unmasked_detail(raw)
    for secret in ("9876543210", "98765", "asha@", "@asha_k", "instagram.com/asha", "20231234567"):
        assert secret not in out


@pytest.mark.ac("AC-61")
@pytest.mark.parametrize(
    "raw",
    ["I scored 92 percent in maths", "I like biology and chemistry", "Class 12, 2 siblings"],
)
def test_ordinary_text_is_left_alone(raw: str) -> None:
    assert mask(raw) == raw and not masker.contains_unmasked_detail(raw)


@pytest.mark.ac("AC-61")
def test_mask_is_idempotent_and_returns_a_masked_token() -> None:
    once = mask("call 9876543210")
    assert isinstance(once, MaskedText) and mask(once) == once and mask(str(once)) == once


@pytest.mark.ac("AC-61")
def test_raw_text_is_refused_at_a_boundary() -> None:
    with pytest.raises(UnmaskedTextError) as e:
        require_masked("call 9876543210", where="gateway")
    assert "9876543210" not in str(e.value)  # the error itself must not leak
    assert require_masked(mask("hi"), where="gateway") == "hi"


@pytest.mark.ac("AC-61")
def test_a_masked_token_cannot_be_made_by_hand() -> None:
    with pytest.raises(TypeError):
        MaskedText("call 9876543210")  # type: ignore[call-arg]


@pytest.mark.ac("AC-61")
def test_string_operations_drop_the_masked_type() -> None:
    assert not isinstance(mask("hi") + " 9876543210", MaskedText)
