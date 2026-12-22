"""Brief stage 1 example (docs/api-contract.md, "a typed answer with multi-slot fill"):
a student types "12th, bio maths. I want to be a doctor". The server saves stage, group and idea in
one answer and skips C2 and C3. The reply below is the contract's own example.
"""

from __future__ import annotations

from runner import Step

TEXT = "12th, bio maths. I want to be a doctor"
EXPIRES = "2026-12-25T10:00:00Z"

CLARITY_VIEW = {
    "state": "CLARITY_BEFORE",
    "mode": "ai",
    "release": "R1",
    "messages": [],
    "step": {
        "kind": "clarity",
        "slot": "clarity_before",
        "text": "How clear are you about your next step?",
        "options": [{"value": str(n), "label": str(n)} for n in range(1, 6)],
        "allow_text": False,
        "allow_skip": True,
    },
    "progress": {"questions_used": 1, "max_questions": 12},
    "last_seq": 3,
    "expires_at": EXPIRES,
}

STEPS = [
    # real today: the session module is merged
    Step("create session", "POST", "/api/sessions", status=201, schema="SessionCreated"),
    # fake until the controller merges: contract shape only
    Step(
        "typed multi-slot answer",
        "POST",
        "/api/sessions/me/answers",
        body={"client_seq": 3, "slot": "stage", "input": "text", "text": TEXT},
        schema="SessionView",
        reply=CLARITY_VIEW,
        fake=True,  # the route exists, but typed multi-slot fill (BE11) is not merged
    ),
    Step(
        "tap the clarity score",
        "POST",
        "/api/sessions/me/answers",
        body={"client_seq": 4, "slot": "clarity_before", "input": "tap", "value": "3"},
        schema="SessionView",
        fake=True,
        reply={
            **CLARITY_VIEW,
            "state": "CONVERSATION",
            "step": {
                "kind": "question",
                "slot": "idea.source",
                "text": "Whose idea was this career?",
                "options": [{"value": "me", "label": "Mine"}],
                "allow_text": True,
                "allow_skip": True,
            },
            "last_seq": 4,
        },
    ),
]
