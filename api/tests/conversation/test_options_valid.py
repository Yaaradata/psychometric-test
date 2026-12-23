"""YAA-196: every option a step offers is accepted by validation, for every slot and stage,
with and without KB-provided lists. Options and validation come from one list."""

from __future__ import annotations

import copy
import csv
from pathlib import Path

import pytest

from app.ai import contracts as c
from app.conversation import slots as sl
from app.conversation.slots import Catalogue
from app.conversation.wiring import kb_options
from app.kb.read.snapshot import KbSnapshot, freeze
from tests.conversation.rig import Rig, make, understand

pytestmark = pytest.mark.asyncio

STAGES = ("studying_12th", "finished_12th", "college_1_3", "final_year")


def _snap() -> KbSnapshot:
    tables = {n: () for n in ("degrees", "group_subjects", "degree_subjects")}
    tables["degrees"] = tuple(
        freeze(r) for r in ({"id": "DG_BSC_CS", "name": "B.Sc Computer Science"},)
    )
    tables["group_subjects"] = tuple(
        freeze({"group_code": g, "subjects": ["Maths", "Physics", "Computer Science"]})
        for g in ("maths_bio", "maths_cs", "commerce", "arts", "pure_sci_bio", "vocational")
    )
    tables["degree_subjects"] = tuple(
        freeze({"degree_id": "DG_BSC_CS", "subject": s}) for s in ("Algorithms", "Databases")
    )
    return KbSnapshot(version=1, release="R2", tables=tables)


def _rig(source: bool) -> Rig:
    r = make()
    if source:
        r.ctl.catalogue = Catalogue(kb_options=kb_options(_snap()))
    return r


async def _walk(r: Rig, stage: str) -> int:
    """Walk one conversation by tapping the first option; at every question step check that each
    offered option is accepted (as a list for a multi-select step). Returns steps checked."""
    await r.to_conversation(stage)
    checked = 0
    for _ in range(40):
        step = r.view.step  # type: ignore[union-attr]
        if step.kind != "question" or not step.slot or not step.options:
            break
        st = copy.deepcopy(await r.state())
        slot = r.ctl.catalogue_slot(step.slot)
        for o in step.options:
            value = [o.value] if step.multi else o.value
            r.ctl._validate_tap(st, slot, value)  # raises ApiError(422) when not accepted
            checked += 1
        first = step.options[0].value
        await r.tap([first] if step.multi else first)
    return checked


@pytest.mark.parametrize("source", [False, True])
@pytest.mark.parametrize("stage", STAGES)
async def test_every_offered_option_is_accepted(stage: str, source: bool) -> None:
    r = _rig(source)
    assert await _walk(r, stage) > 0


@pytest.mark.parametrize("stage", ["studying_12th", "college_1_3"])
async def test_not_sure_on_a_multi_subjects_question_moves_on_as_unknown(stage: str) -> None:
    r = _rig(True)
    await r.to_conversation(stage)
    r.fake.script(c.UNDERSTAND, understand("unclear"), understand("unclear"))
    assert r.view is not None
    view = r.view
    for _ in range(12):
        if view.step.slot == "subjects.liked":
            break
        assert view.step.options
        first = view.step.options[0].value
        view = await r.tap([first] if view.step.multi else first)
    assert view.step.slot == "subjects.liked"
    assert view.step.multi
    await r.type("hmm")
    step = (await r.type("what")).step
    assert step.allow_text is False
    assert step.options and sl.NOT_SURE in [o.value for o in step.options]
    await r.tap([sl.NOT_SURE])
    assert (await r.state()).slots["subjects.liked"].status == "unknown"


def test_kb_options_lists_real_subjects_and_degrees() -> None:
    src = kb_options(_snap())
    got = src("subjects.liked", "studying_12th", {"education.group": "maths_cs"})
    assert [o.value for o in got] == ["maths", "physics", "computer science", "none"]
    degrees = src("education.degree", "college_1_3", {})
    assert [o.value for o in degrees] == ["DG_BSC_CS", "other"]
    sub = src("subjects.hard", "college_1_3", {"education.degree": "DG_BSC_CS"})
    assert [o.label for o in sub] == ["Algorithms", "Databases", "None"]
    # "Other" or no group: every 12th subject, so the student is never left with only "None".
    for profile in ({}, {"education.group": "other"}):
        got = src("subjects.liked", "studying_12th", profile)
        assert [o.value for o in got] == ["maths", "physics", "computer science", "none"]
    # No rows at all: still not stuck.
    empty = kb_options(
        KbSnapshot(
            version=1,
            release="R2",
            tables={n: () for n in ("degrees", "group_subjects", "degree_subjects")},
        )
    )
    assert [o.value for o in empty("subjects.liked", "studying_12th", {})] == ["none"]


def _real_groups() -> KbSnapshot:
    """The subject lists the app ships with."""
    path = Path(__file__).parents[3] / "content" / "wave1" / "group_subjects.csv"
    rows = tuple(
        freeze({"group_code": r["group_code"].lower(), "subjects": r["subjects"].split("|")})
        for r in csv.DictReader(path.open(encoding="utf-8"))
    )
    return KbSnapshot(
        version=1,
        release="R2",
        tables={"degrees": (), "group_subjects": rows, "degree_subjects": ()},
    )


@pytest.mark.parametrize("answer", ["pure_sci_bio", "other"])
async def test_biology_with_computer_science_no_maths(answer: str) -> None:
    """Reported on 23 Dec: two Maths groups were offered, then no subjects at all."""
    r = make()
    r.ctl.catalogue = Catalogue(kb_options=kb_options(_real_groups()))
    await r.to_conversation("finished_12th")
    await r.tap("other")
    view = await r.type("biology with computer science no maths")
    assert [o.value for o in view.step.options or []] == ["pure_sci_bio", "other"]
    view = await r.tap(answer)
    for _ in range(12):
        if view.step.slot == "subjects.liked":
            break
        first = (view.step.options or [])[0].value
        view = await r.tap([first] if view.step.multi else first)
    offered = [o.value for o in view.step.options or []]
    assert {"biology", "computer science", "physics", "chemistry", "none"} <= set(offered)
    assert not [o for o in offered if "maths" in o]
    await r.tap(["computer science"])
    assert (await r.state()).slots["subjects.liked"].value == ["computer science"]
