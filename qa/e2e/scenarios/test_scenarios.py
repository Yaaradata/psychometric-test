"""Scenario tests. Real steps run against the app; fake steps check contract shape only (see
runner.py), so this file does not claim any AC. Run the list with `-rP` to see which is which."""

from __future__ import annotations

import pytest
import stage1_doctor
from fakes import contract
from runner import run


def test_the_contract_checker_rejects_a_bad_reply() -> None:
    """A checker that cannot fail would make every fake step pass for nothing."""
    view = contract.schema("SessionView")
    assert contract.errors(stage1_doctor.CLARITY_VIEW, view) == []
    assert contract.errors({**stage1_doctor.CLARITY_VIEW, "state": "NOPE"}, view)
    assert contract.errors(
        {k: v for k, v in stage1_doctor.CLARITY_VIEW.items() if k != "step"}, view
    )
    bad_step = {**stage1_doctor.CLARITY_VIEW["step"], "kind": "invented"}
    assert contract.errors({**stage1_doctor.CLARITY_VIEW, "step": bad_step}, view)


def test_the_fake_refuses_a_request_that_breaks_the_contract(harness) -> None:  # type: ignore[no-untyped-def]
    from runner import Step

    bad = [
        Step("create", "POST", "/api/sessions", status=201, schema="SessionCreated"),
        Step(
            "bad answer",
            "POST",
            "/api/sessions/me/answers",
            body={"client_seq": 0, "slot": "stage", "input": "shout"},
            reply={},
            fake=True,
        ),
    ]
    with pytest.raises(AssertionError, match="request breaks the contract"):
        run(harness, bad)


def test_stage1_doctor_scenario(harness) -> None:  # type: ignore[no-untyped-def]
    result = run(harness, stage1_doctor.STEPS)
    assert result.real_steps == ["create session"]
    # behaviour of these steps is NOT tested: typed multi-slot fill is not merged, the reply is canned
    assert result.fake_steps == ["typed multi-slot answer", "tap the clarity score"]


def test_checker_handles_nullable_type_lists() -> None:
    node = {"type": ["string", "null"]}
    assert contract.errors(None, node) == []
    assert contract.errors("x", node) == []
    assert contract.errors(3, node)


def test_checker_checks_number_and_integer() -> None:
    assert contract.errors(1.5, {"type": "number", "maximum": 1}) != []
    assert contract.errors(0.5, {"type": "number", "maximum": 1}) == []
    assert contract.errors(True, {"type": "number"})
    assert contract.errors(1.5, {"type": "integer"})


def test_checker_enforces_minitems_minlength_allof() -> None:
    assert contract.errors([1], {"type": "array", "minItems": 2})
    assert contract.errors([1, 2], {"type": "array", "minItems": 2}) == []
    assert contract.errors("", {"type": "string", "minLength": 1})
    both = {"allOf": [{"type": "object", "required": ["a"]}, {"type": "object", "required": ["b"]}]}
    assert contract.errors({"a": 1}, both) == ["$.b: required"]
    assert contract.errors({"a": 1, "b": 2}, both) == []


def test_checker_raises_on_an_unknown_keyword() -> None:
    with pytest.raises(ValueError, match="does not support"):
        contract.errors(1, {"type": "integer", "multipleOf": 2})


def test_checker_rejects_a_non_mapping_properties() -> None:
    with pytest.raises(ValueError, match="properties"):
        contract.errors({}, {"type": "object", "properties": ["a"]})


def test_a_fake_reply_is_checked_against_the_contract_response(harness) -> None:  # type: ignore[no-untyped-def]
    from runner import Step

    steps = [
        Step("create", "POST", "/api/sessions", status=201),
        Step(
            "bad reply",
            "POST",
            "/api/sessions/me/answers",
            body={"client_seq": 3, "slot": "stage", "input": "text", "text": "x"},
            reply={"state": "NOPE"},
            fake=True,
        ),
    ]
    with pytest.raises(AssertionError, match="reply breaks the contract"):
        run(harness, steps)


def test_templated_routes_are_matched_as_real() -> None:
    from types import SimpleNamespace

    import runner

    app = SimpleNamespace(openapi=lambda: {"paths": {"/api/things/{id}": {"get": {}}}})
    h = SimpleNamespace(client=SimpleNamespace(app=app))
    assert runner._is_real(h, "GET", "/api/things/42")
    assert not runner._is_real(h, "POST", "/api/things/42")
    assert not runner._is_real(h, "GET", "/api/other/42")
