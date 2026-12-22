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
    DISTRESS_LANGUAGES,
    DISTRESS_SCREEN_LEVELS,
    DISTRESS_SCREEN_PARTS,
    EXAM_KINDS,
    GROUPS,
    NEXT_3_MONTHS_STAGE,
    NOT_LOADED,
    SHEETS,
    STAGES,
    WORRY_CODES,
    Row,
    Sheet,
    alias_ranks,
    groups,
    needs_degree_first,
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


def parse_sheet(sheet: Sheet, text: str, problems: list[str]) -> Table | None:
    """Parse one sheet's CSV text. Problems go in `problems`; None means the sheet is unusable."""
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = reader.fieldnames or []
    missing = [c for c in sheet.required if c not in header]
    if missing:
        problems.append(
            f"{sheet.file}: missing column(s) {', '.join(missing)}. Add them to the header."
        )
        return None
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
        problems.append(f"{sheet.file}: {len(rows)} rows; the limit is {MAX_ROWS}. Split the file.")
        return None
    return Table(sheet, rows)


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
        table = parse_sheet(sheet, text, problems)
        if table is not None:
            tables[sheet.table] = table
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
            problems.append(f"{f}: tie_priority is missing or not a whole number for {cid}.")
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
        if t.sheet.table == "distress_terms" and r["language"].strip() not in DISTRESS_LANGUAGES:
            problems.append(
                f"{f}: language for {r['term'].strip()!r} ({rid}) is "
                f"{r['language'].strip() or 'blank'!r}. Set it to en, ta or tanglish; "
                "there is no default."
            )
        if t.sheet.table == "distress_screen_text":
            if r["level"].strip() not in DISTRESS_SCREEN_LEVELS:
                problems.append(f"{f}: level for {rid} must be stress, self_harm or any.")
            if r["part"].strip() not in DISTRESS_SCREEN_PARTS:
                problems.append(
                    f"{f}: part for {rid} must be pause_text, helpline_block, welcome_back "
                    "or buttons."
                )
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


def _check_sheet_rules(t: Table, problems: list[str]) -> None:
    """Rules of ADR-0013 for the columns that used to be dropped. One function per table."""
    f = t.sheet.file
    check = _TABLE_RULES.get(t.sheet.table)
    if check is None:
        return
    for r in _loadable(t):
        check(f, t.row_id(r), r, problems)


def _rule_exam(f: str, rid: str, r: Row, problems: list[str]) -> None:
    kind = r["kind"].strip()
    if kind not in EXAM_KINDS:
        problems.append(f"{f}: kind for {rid} is {kind or 'blank'!r}. Use exam or marks_based.")
    hc = r["high_competition"].strip()
    if hc not in ("", "Y", "N"):
        problems.append(f"{f}: high_competition for {rid} is {hc!r}. Use Y, N or leave it blank.")
    n = len(r["student_answer"].strip())
    if n > 400:
        problems.append(
            f"{f}: student_answer for {rid} is {n} characters; the limit is 400. Shorten it."
        )


def _rule_worry(f: str, rid: str, r: Row, problems: list[str]) -> None:
    code = r["worry_code"].strip()
    if code not in WORRY_CODES:
        problems.append(
            f"{f}: worry_code {code!r} in {rid} is not one of {', '.join(WORRY_CODES)}. "
            "Fix the code."
        )
    for col, limit in (("label", 60), ("line", 300), ("action", 300)):
        v = r[col].strip()
        if not v:
            problems.append(f"{f}: {col} is blank for {rid}. Every worry line needs a {col}.")
        elif len(v) > limit:
            problems.append(
                f"{f}: {col} for {rid} is {len(v)} characters; the limit is {limit}. Shorten it."
            )


def _rule_alias(f: str, rid: str, r: Row, problems: list[str]) -> None:
    ranks = alias_ranks(r)
    if ranks is None:  # blank: the sheet order is kept
        return
    n = len(split(r["maps_to_career_ids"]))
    if len(ranks) != n:
        problems.append(
            f"{f}: ranks for {rid} has {len(ranks)} value(s) but maps_to_career_ids has {n} "
            "career(s). Give exactly one rank per career, or leave ranks blank."
        )
    elif sorted(ranks) != list(range(1, n + 1)):
        problems.append(
            f"{f}: ranks for {rid} is {r['ranks'].strip()!r}. Ranks must be exactly 1 to {n}, "
            "each used once."
        )


def _rule_banned(f: str, rid: str, r: Row, problems: list[str]) -> None:
    n = len(r["reason"].strip())
    if n > 300:
        problems.append(f"{f}: reason for {rid} is {n} characters; the limit is 300. Shorten it.")


def _rule_course(f: str, rid: str, r: Row, problems: list[str]) -> None:
    cell = r["eligible_12th_groups"]
    if needs_degree_first(cell) and len(split(cell)) > 1:
        problems.append(
            f"{f}: eligible_12th_groups for {rid} mixes DEGREE_REQUIRED with 12th group codes "
            f"({cell.strip()!r}). Use DEGREE_REQUIRED alone, or list only the 12th groups."
        )


def _rule_glossary(f: str, rid: str, r: Row, problems: list[str]) -> None:
    term, answer = r["term"].strip(), r["student_answer"].strip()
    if not 1 <= len(term) <= 80:
        problems.append(f"{f}: term for {rid} must be 1 to 80 characters. Fix the term.")
    if not 1 <= len(answer) <= 400:
        problems.append(
            f"{f}: student_answer for {rid} must be 1 to 400 characters "
            f"(it is {len(answer)}). Fix the answer."
        )


_TABLE_RULES = {
    "entrance_exams": _rule_exam,
    "worry_lines": _rule_worry,
    "career_aliases": _rule_alias,
    "banned_phrases": _rule_banned,
    "courses": _rule_course,
    "glossary": _rule_glossary,
}


def _check_glossary_terms(t: Table, problems: list[str]) -> None:
    seen: dict[str, str] = {}
    for r in _loadable(t):
        term = r["term"].strip()
        key = term.casefold()
        if key in seen:
            problems.append(
                f"{t.sheet.file}: term {term!r} appears twice ({seen[key]!r} and {term!r}). "
                "Keep one row per term (case does not matter)."
            )
        else:
            seen[key] = term


def _check_worry_codes_unique(t: Table, problems: list[str]) -> None:
    seen: set[str] = set()
    for r in t.rows:
        code = r["worry_code"].strip()
        if code in seen:
            problems.append(
                f"{t.sheet.file}: worry_code {code} appears twice. Keep one line per code."
            )
        seen.add(code)


def _check_copied_steps(tables: dict[str, Table], problems: list[str]) -> int:
    """pathway_steps rows with step_no 101+ must copy an action_templates line (ADR-0013 #7)."""
    steps, actions = tables.get("pathway_steps"), tables.get("action_templates")
    if steps is None or actions is None:
        return 0
    lines: set[tuple[str, str, str]] = {
        (a["career_id"].strip(), st, a["text"].strip())
        for a in actions.rows
        for st in split(a["stage"])
    }
    skipped = 0
    for r in steps.rows:
        if not (steps.sheet.skip and steps.sheet.skip(r)):
            continue
        skipped += 1
        stage = NEXT_3_MONTHS_STAGE.get(r["step_type"].strip())
        key = (r["career_id"].strip(), stage or "", r["text"].strip())
        if key not in lines:
            problems.append(
                f"{steps.sheet.file}: {r['step_id'].strip()} (step_no {r['step_no'].strip()}) "
                f"is not a copy of any action_templates.csv line for {r['career_id'].strip()} "
                f"at stage {stage or r['step_type'].strip()}. Make the text match that line, "
                "or move it to action_templates.csv."
            )
    return skipped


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


def scan_row(
    f: str, rid: str, r: Row, own: str, text_cols: tuple[str, ...], c11_cols: tuple[str, ...] = ()
) -> tuple[list[str], list[tuple[str, str, str]]]:
    """Text checks for one row: (problems, blocking). `blocking` is (row id, column, code) for the
    C11 findings (instruction-like text, a web address other than the row's own source_url).

    Shared by the CSV load checks and the admin API, which scans a draft again when it is approved.
    `c11_cols` are columns that get only the C11 checks (tables with no CSV sheet).
    """
    problems: list[str] = []
    blocking: list[tuple[str, str, str]] = []
    for col, value in r.items():
        if col == "source_url" or not value:
            continue
        if value.startswith(_FORMULA_START) and col in text_cols:
            problems.append(
                f"{f}: {col} of {rid} starts with {value[0]!r}, which a spreadsheet would run "
                "as a formula. Remove that character."
            )
        if col not in text_cols and col not in c11_cols:
            continue
        for label, pat in _DATE_FEE_COLLEGE if col in text_cols else ():
            m = pat.search(value)
            if m:
                problems.append(
                    f"{f}: {col} of {rid} contains {label} ({m.group(0).strip()!r}). "
                    "KB text has no dates, fees, salaries or colleges; "
                    "remove it or point to the official site."
                )
        if _INSTRUCTION.search(value):
            blocking.append((rid, col, "INSTRUCTION_LIKE_TEXT"))
        for url in _URL.findall(value):
            if url.rstrip(".,;") != own:
                blocking.append((rid, col, "OFF_SOURCE_URL"))
    return problems, blocking


_BLOCKING_MESSAGE = {
    "INSTRUCTION_LIKE_TEXT": "has instruction-like text (INSTRUCTION_LIKE_TEXT). "
    "Rewrite it as plain facts.",
    "OFF_SOURCE_URL": "has a web address other than the row's own source_url (OFF_SOURCE_URL). "
    "Remove it.",
}


def _check_text(
    t: Table, problems: list[str], blocking: list[tuple[str, str, str]] | None = None
) -> None:
    """`blocking`: when given, C11 findings go there as (row id, column, code), not problems."""
    f = t.sheet.file
    for r in _loadable(t):
        rid = t.row_id(r)
        found, flagged = scan_row(f, rid, r, source_url_of(r) or "", t.sheet.text_cols)
        problems.extend(found)
        if blocking is not None:
            blocking.extend(flagged)
        else:
            problems.extend(
                f"{f}: {col} of {rid} {_BLOCKING_MESSAGE[code]}" for rid, col, code in flagged
            )


def run_checks(
    tables: dict[str, Table],
    release: str,
    extra_known: dict[str, set[str]] | None = None,
    blocking: list[tuple[str, str, str]] | None = None,
) -> list[str]:
    """All checks over the parsed sheets. `extra_known` adds IDs already approved in the DB.

    `blocking` (the admin import) collects C11 findings as (row id, column, code) warnings that a
    fact checker must clear on approval, instead of failing the row. The CLI loader leaves it
    unset, so there they stay load problems.
    """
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
        _check_text(t, problems, blocking)
        _check_sheet_rules(t, problems)
    if "glossary" in tables:
        _check_glossary_terms(tables["glossary"], problems)
    if "worry_lines" in tables:
        _check_worry_codes_unique(tables["worry_lines"], problems)
    _check_copied_steps(tables, problems)
    _check_refs(tables, known, problems)
    return problems
