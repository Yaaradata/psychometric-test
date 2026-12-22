"""`PersonaGateway`: a deterministic stand-in for the model, for browser acceptance (YAA-186).

Installed by `AI_GATEWAY=fake`, which `Settings` accepts only when `APP_ENV` is `dev` or `test`.
It makes no network call and never reads the OpenRouter key. It answers from the same inputs the
five prototype personas use in `tests/golden/*.json`, so a UI run of a persona's answers ends in
the same profile (and so the same main and alternative careers) as the golden file:

* `word`        returns the standard wording cut to its first question (one question, at most 25
                words: the AC-18 checks), so the UI keeps the usual text and the session is not
                switched to tap-only.
* `understand`  reads typed text: a student question gets a reply from the first KB snippet; "don't
                know" is `dont_know`; a free-text idea that names a golden persona's idea gets the
                golden career ids; text for a button slot is matched to the offered codes, and an
                unmatched text on a slot that offers `other` becomes `other` (the "Other" cases).
* `report`      and anything else unscripted fail with `error`, so the report writer uses its
                template report (the same fallback as a real provider outage). The golden careers
                come from the deterministic builder, not from the model.

Replies you script (`script(...)`, as on `FakeGateway`) are used first.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.ai import contracts as c
from app.ai.contracts import AiOutcome, AiRequest
from app.ai.fake import Failure, FakeGateway

PERSONAS = ("divya", "arjun", "meena", "karthik", "sneha")
_IDEAS = Path(__file__).with_name("persona_ideas.json")
FREE_TEXT = "<free_text>"
_DONT_KNOW = re.compile(r"\b(don'?t know|do not know|no idea|not sure|can'?t say|dunno)\b", re.I)
_NORM = re.compile(r"[^a-z0-9]+")


def _norm(s: str) -> str:
    return _NORM.sub(" ", s.lower()).strip()


def shipped_ideas() -> dict[str, list[str]]:
    """idea text (normalised) -> matched career ids. The data file is a copy of the personas'
    `profile.idea` in tests/golden (the image carries no tests; a test keeps the two equal)."""
    raw = json.loads(_IDEAS.read_text(encoding="utf-8"))
    return {_norm(k): list(v) for k, v in raw.items()}


class PersonaGateway(FakeGateway):
    def __init__(self, ideas: dict[str, list[str]] | None = None) -> None:
        super().__init__()
        self.ideas = shipped_ideas() if ideas is None else ideas

    async def run(self, req: AiRequest) -> AiOutcome:
        if self.scripts[req.job]:
            return await super().run(req)
        reply = self._reply(req.job, req.user)
        if reply is None:  # unscripted job: fail like a provider outage
            self.scripts[req.job].append(Failure(c.ERROR, 1))
        else:
            self.scripts[req.job].append(reply)
        return await super().run(req)

    def _reply(self, job: str, doc: Mapping[str, Any]) -> dict[str, Any] | None:
        if job == c.WORD:
            return {"slot": doc["slot"], "text": _one_question(str(doc["standard_wording"]))}
        if job == c.UNDERSTAND:
            return self._understand(doc)
        return None

    def _understand(self, doc: Mapping[str, Any]) -> dict[str, Any]:
        text = str(doc.get("student_text", "")).strip()
        slot = str(doc["current_slot"])
        offered: list[Any] = next((s["values"] for s in doc["slots"] if s["slot"] == slot), [])
        out: dict[str, Any] = {
            "kind": "unclear", "items": [], "reply": None, "distress": "none",
            "suggested_career_ids": [], "kb_ids_used": [],
        }  # fmt: skip
        snippets = doc.get("kb_snippets") or []
        if snippets and "?" in text:
            first = snippets[0]
            sentence = re.split(r"(?<=[.!?])\s", str(first["text"]).strip())[0]
            return {**out, "kind": "student_question", "reply": sentence[:300],
                    "kb_ids_used": [first["id"]]}  # fmt: skip
        if _DONT_KNOW.search(text) and FREE_TEXT not in offered:
            return {**out, "kind": "dont_know"}
        if FREE_TEXT in offered:
            n = _norm(text)
            ids = next((v for k, v in self.ideas.items() if k and k in n), [])
            if not ids and _DONT_KNOW.search(text):
                item = {"slot": slot, "value": "not_sure", "confidence": 0.9}
                return {**out, "kind": "answer", "items": [item]}
            return {**out, "kind": "answer", "suggested_career_ids": ids[:3]}
        hits = _match(text, [str(v) for v in offered])
        if not hits and "other" in offered and text:
            hits = ["other"]
        if not hits:
            return out
        multi = len(hits) > 1
        return {**out, "kind": "answer",
                "items": [{"slot": slot, "value": hits[:3] if multi else hits[0],
                           "confidence": 0.9}]}  # fmt: skip


def _one_question(standard: str) -> str:
    """The standard wording as one question of at most 25 words."""
    m = re.match(r"[^?]*\?", standard.strip())
    q = m.group(0) if m else standard.strip().rstrip(".!") + "?"
    words = q.split()
    return q if len(words) <= 25 else " ".join(words[:24]).rstrip(",;:.") + "?"


def _match(text: str, codes: list[str]) -> list[str]:
    """Offered codes the text names: by code words (`own_interest` -> "own interest"), or by the
    code itself for subject-like codes. Longest names first so "maths cs" beats "maths"."""
    n = f" {_norm(text)} "
    found = [
        code for code in sorted(codes, key=len, reverse=True)
        if code not in ("other", FREE_TEXT) and f" {_norm(code)} " in n
    ]  # fmt: skip
    return found
