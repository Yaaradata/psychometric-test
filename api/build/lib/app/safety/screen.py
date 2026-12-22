"""One entry point for every typed message (ai-call-design §10, spec §4.3 step "Text").

    screened = screen_typed_text(raw, kb.distress_terms)
    if not screened.ai_allowed:      # word-list hit → pause, NO AI call
        pause(screened.distress.db_level, excerpt=screened.text)
    else:
        understand(screened.text)    # MaskedText: the gateway accepts it

The raw text never leaves the request handler; only `screened.text` (a `MaskedText`) goes on to
the AI gateway, the `turn` row, `distress_flag.masked_excerpt` and logs.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.safety import distress
from app.safety.masker import MaskedText, mask


@dataclass(frozen=True, slots=True)
class Screened:
    text: MaskedText
    distress: distress.DistressResult

    @property
    def ai_allowed(self) -> bool:
        """False on any word-list hit: the session pauses before any AI call (FR-50, T10)."""
        return not self.distress.hit


def screen_typed_text(raw: str, terms: Sequence[distress.DistressTerm]) -> Screened:
    masked = mask(raw)
    return Screened(masked, distress.check(masked, terms))


def excerpt(text: MaskedText, limit: int = 200) -> MaskedText:
    """`distress_flag.masked_excerpt` (varchar 200). Cut, then masked again so it stays a token."""
    return mask(str(text)[:limit])
