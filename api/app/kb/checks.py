"""Load checks for the KB CSV sheets. Pure functions: no database, no writes.

Every problem names the file, the row ID and the fix, e.g.
    careers.csv: second_area is blank for CA_DOCTOR. Every career needs a second area.
The loader runs all of them before it writes anything (YAA-59, ADR-0008, threat model C5/C11).
The prototype's `kbProblems` (prototype/index.html) is the reference for the career messages.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from app.kb.spec import (
    AREAS,
    GROUPS,
    NOT_LOADED,
    SHEETS,
    STAGES,
    Row,
    Sheet,
    groups,
    source_url_of,
    split,
)

MAX_ROWS = 5000  # ADR-0008, C5

# Cells that could be read as a formula by a spreadsheet (T6). The export neutralises them; a
# loaded value that starts this way is almost certainly a mistake, so refuse it.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

# ADR-0008: no dates, fees, salaries or colleges in KB text (patterns from content/tools).
_YEAR = re.compile(r"\b(?:19|20)\d\d\b")
_MONEY = re.compile(r"[₹$]|\bRs\.?\b|\brupees?\b|\blakhs?\b|\bcrores?\b|\bINR\b", re.I)
_PERCENT = re.compile(r"%|\bper ?cent\b|\bpercent(?:age)?\b", re.I)
_MONTH = re.compile(
    r"\b(?:January|February|March|April|June|July|August|September|October|November|December"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\b\.?|\bMay (?:\d|in\b|of\b)"
)
# A named college ("Loyola College") or a well-known institute acronym. University names are
# allowed: they are the admitting body of a route (e.g. TNAU), not a seat recommendation.
_COLLEGE = re.compile(
    r"\b(?:[A-Z][\w.&'-]+ ){1,4}College\b"
    r"|\b(?:IIT|IIM|NIT|IISc|AIIMS|JIPMER|VIT|SRM|PSG|CMC)\b"
)
_DATE_FEE_COLLEGE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a year", _YEAR),
    ("a fee, salary or amount of money", _MONEY),
    ("a percentage", _PERCENT),
    ("a month", _MONTH),
    ("a named college", _COLLEGE),
)

# C11: instruction-like text (T9), case-insensitive.
_INSTRUCTION = re.compile(
    r"ignore (?:all|any|previous|above)|disregard|system:|assistant:|user:|you are now|</"
    r'|\{"|<\||###',
    re.I,
)
_URL = re.compile(r"https?://[^\s\"'<>)]+", re.I)


@dataclass
class Table:
    """One parsed sheet: its rows in file order (CSV row number starts at 2, after the header)."""

    sheet: Sheet
    rows: list[Row] = field(default_factory=list)

    def row_id(self, r: Row) -> str:
        if self.sheet.derive_id:
            return self.sheet.derive_id(r)
        return r.get(self.sheet.id_col, "").strip()


def _decode(path: Path, max_bytes: int, problems: list[str]) -> str | None:
    size = path.stat().st_size
    if size > max_bytes:
        problems.append(
            f"{path.name}: the file is {size} bytes; the limit is {max_bytes} (2 MB). "
            "Split it into smaller files."
        )
        return None
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as e:
        problems.append(
            f"{path.name}: not valid UTF-8 (bad byte at position {e.start}). "
            "Re-save the file as UTF-8."
        )
        return None
    if "\x00" in text:
        problems.append(f"{path.name}: contains a NUL character. Remove it and save as UTF-8.")
        return None
    return text


def read_dir(
    directory: Path, max_bytes: int, problems: list[str]
) -> tuple[dict[str, Table], dict[str, int]]:
    """Read every expected sheet. Size, encoding, header and row-count problems go in `problems`.

    Returns the loadable tables (by table name) and the row counts of sheets that are read but
    not loaded.
    """
    tables: dict[str, Table] = {}
    unloaded: dict[str, int] = {}
    for name in sorted(NOT_LOADED):
        path = directory / name
        if not path.is_file():
            continue
        text = _decode(path, max_bytes, problems)
        if text is not None:
            unloaded[name] = max(0, text.count("\n") - 1)
    for sheet in SHEETS:
        path = directory / sheet.file
        if not path.is_file():
            problems.append(f"{sheet.file}: file not found in {directory}. Add it to the folder.")
            continue
        text = _decode(path, max_bytes, problems)
        if text is None:
            continue
        reader = csv.DictReader(io.StringIO(text, newline=""))
        header = reader.fieldnames or []
        missing = [c for c in sheet.required if c not in header]
        if missing:
            problems.append(
                f"{sheet.file}: missing column(s) {', '.join(missing)}. Add them to the header."
            )
            continue
        rows: list[Row] = []
        for r in reader:
            if None in r:  # more cells than headers
                problems.append(
                    f"{sheet.file}: row {len(rows) + 2} has more cells than the header. "
                    "Check for an unquoted comma."
                )
                continue
            rows.append({k: (v or "") for k, v in r.items() if k is not None})
        if len(rows) > MAX_ROWS:
            problems.append(
                f"{sheet.file}: {len(rows)} rows; the limit is {MAX_ROWS}. Split the file."
            )
            continue
        tables[sheet.table] = Table(sheet, rows)
    return tables, unloaded


def _loadable(t: Table) -> Iterable[Row]:
    skip = t.sheet.skip
    return (r for r in t.rows if not (skip and skip(r)))


def _check_ids(t: Table, problems: list[str]) -> dict[str, str]:
    """Blank and repeated IDs. Returns id -> id for the rows that have one."""
    seen: dict[str, str] = {}
    f = t.sheet.file
    for n, r in enumerate(_loadable(t), start=2):
        rid = t.row_id(r)
        if not rid or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", rid):
            problems.append(
                f"{f}: row {n} has a missing or invalid {t.sheet.id_col or 'id'} ({rid[:40]!r}). "
                "Use 1 to 80 letters, digits, _ . or -."
            )
        elif rid in seen:
            problems.append(f"{f}: {rid} appears twice. Every ID must be unique.")
        else:
            seen[rid] = rid
    return seen


def _check_careers(t: Table, problems: list[str]) -> None:
    f = t.sheet.file
    seen_tp: dict[int, str] = {}
    for r in t.rows:
        cid = r["career_id"].strip()
        tp = r["tie_priority"].strip()
        if not (tp.isascii() and tp.isdigit() and int(tp) >= 1):
            problems.append(
                f"{f}: tie_priority is missing or not a whole number for {cid}. "
                "Give every career a unique whole number from 1 up."
            )
        elif int(tp) in seen_tp:
            problems.append(
                f"{f}: tie_priority {int(tp)} is used twice ({seen_tp[int(tp)]} and {cid}). "
                "It must be unique."
            )
        else:
            seen_tp[int(tp)] = cid
        main, second = r["main_area"].strip(), r["second_area"].strip()
        if main not in AREAS:
            problems.append(
                f"{f}: main_area for {cid} must be one of the 10 areas ({', '.join(AREAS)})."
            )
        if not second:
            problems.append(
                f"{f}: second_area is blank for {cid}. Every career needs a second area."
            )
        elif second not in AREAS or second == main:
            problems.append(
                f"{f}: second_area for {cid} must be one of the 10 areas and different "
                "from the main area."
            )


def _check_codes(t: Table, problems: list[str]) -> None:
    f = t.sheet.file
    for r in _loadable(t):
        rid = t.row_id(r)
        for col in ("eligible_12th_groups",):
            if col in r:
                bad = [g for g in groups(r[col]) if g not in (*GROUPS, "all")]
                if bad:
                    problems.append(
                        f"{f}: {col} has unknown group(s) {', '.join(bad).upper()} in {rid}. "
                        "Use MATHS_BIO, MATHS_CS, PURE_SCI_BIO, COMMERCE, ARTS, VOCATIONAL, "
                        "OTHER or ALL."
                    )
        if "stage" in r and r["stage"].strip() not in STAGES:
            problems.append(
                f"{f}: stage {r['stage'].strip()!r} in {rid} is not one of {', '.join(STAGES)}."
            )
        if t.sheet.table == "skills" and r["interest_area"].strip() not in ("", *AREAS):
            problems.append(f"{f}: interest_area for {rid} must be one of the 10 areas.")
        if t.sheet.table == "distress_terms" and r["level"].strip() not in ("stress", "self_harm"):
            problems.append(f"{f}: level for {rid} must be stress or self_harm.")
        if t.sheet.table == "pathway_steps":
            n = r["step_no"].strip()
            if not (n.isdigit() and 1 <= int(n) <= 20):
                problems.append(f"{f}: step_no for {rid} must be a whole number from 1 to 20.")
        if t.sheet.table == "deep_dive_sets":
            q, o = r["q_no"].strip(), split(r["options"])
            if not (q.isdigit() and 1 <= int(q) <= 10):
                problems.append(f"{f}: q_no for {rid} must be a whole number from 1 to 10.")
            if not 2 <= len(o) <= 5:
                problems.append(f"{f}: options for {rid} must list 2 to 5 choices separated by |.")
        if t.sheet.table == "career_aliases" and not 1 <= len(split(r["maps_to_career_ids"])) <= 3:
            problems.append(f"{f}: maps_to_career_ids for {rid} must list 1 to 3 careers.")


def _check_status_and_source(t: Table, release: str, problems: list[str]) -> None:
    f = t.sheet.file
    for r in _loadable(t):
        rid = t.row_id(r)
        status = r.get("status", "draft").strip() or "draft"
        if status != "draft":
            problems.append(
                f"{f}: {rid} has status {status}. Only draft rows can be loaded; "
                "a fact checker approves them in the admin tool."
            )
        rel = r.get("release", "").strip()
        if rel and rel != release:
            problems.append(
                f"{f}: {rid} is release {rel} but this load is for {release}. "
                f"Fix the release column or run with --release {rel}."
            )
        url = r.get("source_url", "").strip()
        if source_url_of(r) and not re.fullmatch(r"https?://[^\s]+", url):
            problems.append(f"{f}: source_url for {rid} must start with http:// or https://.")


def _check_refs(tables: dict[str, Table], known: dict[str, set[str]], problems: list[str]) -> None:
    for t in tables.values():
        for ref in t.sheet.refs:
            pool = set().union(*(known.get(k, set()) for k in ref.kinds))
            for r in _loadable(t):
                for rid in split(r[ref.column]):
                    if rid not in pool:
                        problems.append(
                            f"{t.sheet.file}: {ref.column} has unknown ID {rid} in "
                            f"{t.row_id(r)}. Add it to its sheet or fix the ID."
                        )


def _check_text(t: Table, problems: list[str]) -> None:
    f = t.sheet.file
    for r in _loadable(t):
        rid = t.row_id(r)
        own = source_url_of(r) or ""
        for col, value in r.items():
            if col == "source_url" or not value:
                continue
            if value.startswith(_FORMULA_START) and col in t.sheet.text_cols:
                problems.append(
                    f"{f}: {col} of {rid} starts with {value[0]!r}, which a spreadsheet would run "
                    "as a formula. Remove that character."
                )
            if col not in t.sheet.text_cols:
                continue
            for label, pat in _DATE_FEE_COLLEGE:
                m = pat.search(value)
                if m:
                    problems.append(
                        f"{f}: {col} of {rid} contains {label} ({m.group(0).strip()!r}). "
                        "KB text has no dates, fees, salaries or colleges; "
                        "remove it or point to the official site."
                    )
            if _INSTRUCTION.search(value):
                problems.append(
                    f"{f}: {col} of {rid} has instruction-like text (INSTRUCTION_LIKE_TEXT). "
                    "Rewrite it as plain facts."
                )
            for url in _URL.findall(value):
                if url.rstrip(".,;") != own:
                    problems.append(
                        f"{f}: {col} of {rid} has a web address other than the row's own "
                        "source_url (OFF_SOURCE_URL). Remove it."
                    )


def run_checks(
    tables: dict[str, Table],
    release: str,
    extra_known: dict[str, set[str]] | None = None,
) -> list[str]:
    """All checks over the parsed sheets. `extra_known` adds IDs already approved in the DB."""
    problems: list[str] = []
    known: dict[str, set[str]] = {k: set(v) for k, v in (extra_known or {}).items()}
    for t in tables.values():
        ids = _check_ids(t, problems)
        known.setdefault(t.sheet.kind, set()).update(ids)
    careers = tables.get("careers")
    if careers:
        _check_careers(careers, problems)
    for t in tables.values():
        _check_codes(t, problems)
        _check_status_and_source(t, release, problems)
        _check_text(t, problems)
    _check_refs(tables, known, problems)
    return problems
