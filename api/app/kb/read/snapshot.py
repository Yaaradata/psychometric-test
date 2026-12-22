"""KbSnapshot: the approved KB at one snapshot version, deeply immutable.

Rows are read-only mappings (lists inside them are tuples) and each table is a tuple sorted by
`id`, so the same snapshot always compares equal and iterates in the same order. The pathway
builder is a pure function of (profile, snapshot, rules) and relies on both (ADR-0004).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

Row = Mapping[str, Any]

# Every KB table (db/migrations 0003 + 0010 glossary). Kept in sync with kb_tables by a DB test.
KB_TABLES: tuple[str, ...] = (
    "action_templates",
    "banned_phrases",
    "career_aliases",
    "careers",
    "courses",
    "deep_dive_sets",
    "degree_subjects",
    "degrees",
    "distress_screen_text",
    "distress_terms",
    "entrance_exams",
    "glossary",
    "group_subjects",
    "interest_items",
    "internship_types",
    "pathway_steps",
    "question_options",
    "report_template",
    "skills",
    "talk_it_over_questions",
    "tie_breakers",
    "worry_lines",
)


def freeze(value: Any) -> Any:
    """Deep, read-only copy of JSON-like data: dict -> mapping proxy, list -> tuple."""
    if isinstance(value, Mapping):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, list | tuple):
        return tuple(freeze(v) for v in value)
    return value


@dataclass(frozen=True, slots=True)
class KbSnapshot:
    """`tables` maps every table name in KB_TABLES to its rows (possibly empty)."""

    version: int
    release: str
    tables: Mapping[str, tuple[Row, ...]]

    @classmethod
    def build(
        cls, version: int, release: str, raw: Mapping[str, list[dict[str, Any]]]
    ) -> KbSnapshot:
        unknown = set(raw) - set(KB_TABLES)
        if unknown:
            raise ValueError(f"not KB tables: {sorted(unknown)}")
        tables = {
            name: tuple(sorted((freeze(r) for r in raw.get(name, ())), key=lambda r: r["id"]))
            for name in KB_TABLES
        }
        return cls(version=version, release=release, tables=MappingProxyType(tables))

    def table(self, name: str) -> tuple[Row, ...]:
        return self.tables[name]

    def by_id(self, name: str, row_id: str) -> Row | None:
        return next((r for r in self.tables[name] if r["id"] == row_id), None)

    # Names used by the builder, the quiz, the safety module and the report (spec 6.9).
    @property
    def careers(self) -> tuple[Row, ...]:
        return self.tables["careers"]

    @property
    def courses(self) -> tuple[Row, ...]:
        return self.tables["courses"]

    @property
    def exams(self) -> tuple[Row, ...]:
        return self.tables["entrance_exams"]

    @property
    def steps(self) -> tuple[Row, ...]:
        return self.tables["pathway_steps"]

    @property
    def aliases(self) -> tuple[Row, ...]:
        return self.tables["career_aliases"]

    @property
    def glossary(self) -> tuple[Row, ...]:
        return self.tables["glossary"]

    @property
    def quiz_items(self) -> tuple[Row, ...]:
        return self.tables["interest_items"]

    @property
    def tie_breakers(self) -> tuple[Row, ...]:
        return self.tables["tie_breakers"]

    @property
    def deep_dive_sets(self) -> tuple[Row, ...]:
        return self.tables["deep_dive_sets"]

    @property
    def worry_lines(self) -> tuple[Row, ...]:
        return self.tables["worry_lines"]

    @property
    def talk_it_over(self) -> tuple[Row, ...]:
        return self.tables["talk_it_over_questions"]

    @property
    def action_templates(self) -> tuple[Row, ...]:
        return self.tables["action_templates"]

    @property
    def distress_terms(self) -> tuple[Row, ...]:
        return self.tables["distress_terms"]

    @property
    def banned_phrases(self) -> tuple[Row, ...]:
        return self.tables["banned_phrases"]

    @property
    def report_template(self) -> tuple[Row, ...]:
        return self.tables["report_template"]
