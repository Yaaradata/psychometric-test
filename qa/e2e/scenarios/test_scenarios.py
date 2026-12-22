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
    assert contract.errors({k: v for k, v in stage1_doctor.CLARITY_VIEW.items() if k != "step"}, view)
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
        ),
    ]
    with pytest.raises(AssertionError, match="request breaks the contract"):
        run(harness, bad)


def test_stage1_doctor_scenario(harness) -> None:  # type: ignore[no-untyped-def]
    result = run(harness, stage1_doctor.STEPS)
    assert result.real_steps == ["create session"]
    # behaviour of these steps is NOT tested: the controller is not merged, the reply is canned
    assert result.fake_steps == ["typed multi-slot answer", "tap the clarity score"]
