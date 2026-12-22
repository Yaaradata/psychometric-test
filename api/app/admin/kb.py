"""KB admin service: drafts, import, four-eyes approval, reject, audit (FR-53, FR-54, ADR-0008).

Runs on the admin pool only (role `app_admin`: SELECT/INSERT/UPDATE on the KB tables, no DELETE;
INSERT/SELECT on `audit_log`). The database is the second lock: `kb_row_guard` keeps a row's
content frozen after approval, `kb_approval_check` refuses an approval without a fact checker, a
different author, an opened source and an audit row from the same transaction, and
`kb_bump_snapshot` bumps `kb_snapshot` (which makes the KB read service reload) and supersedes
the old live version in that same transaction. This module checks first, so the caller gets a
precise error, and maps whatever the database still refuses.

Edit = a new draft: the live version stays live until a draft is approved (KB-4). A draft that
already exists is updated in place (one open draft per row).
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any

from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.admin.auth import Admin, audit
from app.kb.checks import Table, parse_sheet, run_checks, scan_row
from app.kb.load import build_rows
from app.kb.spec import AREAS, SHEETS, Sheet
from app.safety.errors import ApiError
from app.session.clock import Clock, utcnow

tracer = trace.get_tracer("app.admin.kb")

# KbTableName in api/openapi.yaml (a test keeps the two in step).
KB_TABLES = (
    "careers career_aliases courses entrance_exams pathway_steps skills deep_dive_sets "
    "group_subjects degrees degree_subjects internship_types interest_items tie_breakers "
    "action_templates worry_lines talk_it_over_questions banned_phrases distress_terms "
    "report_template question_options distress_screen_text glossary"
).split()
SHEET_BY_TABLE: dict[str, Sheet] = {s.table: s for s in SHEETS}
RELEASES = ("R1", "R2")
STATUSES = ("draft", "approved", "rejected", "superseded")
BLOCKING_CODES = ("INSTRUCTION_LIKE_TEXT", "OFF_SOURCE_URL")

# Columns the service owns. Everything else on a KB table is content (`data`).
GOVERNANCE = frozenset(
    "id version status release ai_drafted source_name source_url source_url_opened checked_by "
    "checked_on content_sha rejected_reason created_by created_at updated_by updated_at editors "
    "approved_by approved_at superseded_at kb_version_from kb_version_to".split()
)
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_TOKEN = re.compile(r"[A-Za-z0-9_.-]+")
_SELECT = (
    "SELECT to_jsonb(t) AS j, cb.username AS created_by_n, ab.username AS approved_by_n, "
    "kb.username AS checked_by_n FROM {table} t "
    "JOIN admin_user cb ON cb.id = t.created_by "
    "LEFT JOIN admin_user ab ON ab.id = t.approved_by "
    "LEFT JOIN admin_user kb ON kb.id = t.checked_by"
)


def _fields(*items: tuple[str, str]) -> dict[str, Any]:
    return {"fields": [{"path": p, "type": t} for p, t in items]}


def _quote(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (list, dict)):  # string arrays and jsonb such as question options
        found: list[str] = []

        def walk(x: Any) -> None:
            if isinstance(x, str):
                found.append(x)
            elif isinstance(x, list):
                for y in x:
                    walk(y)
            elif isinstance(x, dict):
                for y in x.values():
                    walk(y)

        walk(value)
        return " | ".join(found)
    return ""


def _sha(content: dict[str, Any], source_name: str | None, source_url: str | None, ai: bool) -> str:
    body = {
        "c": content,
        "source_name": source_name or "",
        "source_url": source_url,
        "ai_drafted": ai,
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _cursor(*parts: Any) -> str:
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode()


def _cursor_vals(parts: list[Any], kinds: tuple[type, ...]) -> tuple[Any, ...]:
    """Cursor parts coerced to the given types, else 422 instead of a 500."""
    try:
        return tuple(k(p) for p, k in zip(parts, kinds, strict=True))
    except (ValueError, TypeError):
        raise ApiError(422, "VALIDATION_ERROR", _fields(("cursor", "invalid"))) from None


def _uncursor(cursor: str | None) -> list[Any] | None:
    if not cursor:
        return None
    try:
        parts = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except ValueError:
        raise ApiError(422, "VALIDATION_ERROR", _fields(("cursor", "invalid"))) from None
    if not isinstance(parts, list):
        raise ApiError(422, "VALIDATION_ERROR", _fields(("cursor", "invalid")))
    return parts


@contextmanager
def db_errors() -> Iterator[None]:
    """Turn what the database still refuses into the contract's errors. Never echoes values."""
    try:
        yield
    except DBAPIError as exc:
        orig = exc.orig
        state = getattr(orig, "sqlstate", None) or ""
        diag = getattr(orig, "diag", None)
        message = (getattr(diag, "message_primary", None) or "") if diag else ""
        if message.startswith("SELF_APPROVAL"):
            raise ApiError(403, "SELF_APPROVAL") from None
        if state == "23505":
            raise ApiError(409, "STATE_CONFLICT") from None
        if state.startswith("22") or state in ("23502", "23503", "23514", "23000"):
            column = (getattr(diag, "column_name", None) or "") if diag else ""
            constraint = (getattr(diag, "constraint_name", None) or "") if diag else ""
            if "second_area" in constraint:
                column = "second_area"
            path = f"data.{column}" if column else "data"
            raise ApiError(422, "VALIDATION_ERROR", _fields((path, "database_refused"))) from None
        raise


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    next_cursor: str | None


def career_problems(data: dict[str, Any]) -> list[str]:
    """The career rules that need a whole row (BE3 checks, migration 0008)."""
    out = []
    main, second = (data.get("main_area") or "").strip(), (data.get("second_area") or "").strip()
    if main not in AREAS:
        out.append("careers: main_area must be one of the 10 areas.")
    if not second:
        out.append("careers: second_area is blank. Every career needs a second area.")
    elif second not in AREAS or second == main:
        out.append("careers: second_area must be one of the 10 areas and differ from main_area.")
    return out


def _scan(
    table: str, rid: str, cols: dict[str, str], url: str | None
) -> tuple[list[str], list[tuple[str, str, str]]]:
    """scan_row for a stored or incoming row. A table with no CSV sheet has no text column list,
    so every content column gets the C11 checks (instruction-like text, off-source URLs)."""
    sheet = SHEET_BY_TABLE.get(table)
    if sheet:
        return scan_row(table, rid, cols, url or "", sheet.text_cols)
    return scan_row(table, rid, cols, url or "", (), tuple(cols))


def validation_of(table: str, row: dict[str, Any]) -> dict[str, Any]:
    """RowValidation for one stored row: errors fail approval, blocking warnings must be cleared."""
    cols = {k: _as_text(v) for k, v in row["data"].items()}
    errors, blocking = _scan(table, row["id"], cols, row.get("source_url"))
    if table == "careers":
        errors += career_problems(row["data"])
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": [],
        "blocking_warnings": [{"code": c, "field": f} for _, f, c in blocking],
    }


class KbAdmin:
    def __init__(self, engine: AsyncEngine, release: str, clock: Clock = utcnow) -> None:
        self.engine = engine
        self.release = release
        self.clock = clock
        self._types: dict[str, dict[str, str]] = {}

    # ---- helpers -----------------------------------------------------------------------

    @staticmethod
    def check_table(table: str) -> str:
        if table not in KB_TABLES:
            raise ApiError(404, "NOT_FOUND")
        return table

    async def _column_types(self, conn: AsyncConnection, table: str) -> dict[str, str]:
        """Content column -> SQL type, read from the catalog once per table."""
        if table not in self._types:
            res = await conn.execute(
                text(
                    "SELECT a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
                    "WHERE a.attrelid = to_regclass(:t) AND a.attnum > 0 AND NOT a.attisdropped"
                ),
                {"t": f"public.{table}"},
            )
            self._types[table] = {n: t for n, t in res if n not in GOVERNANCE}
        return self._types[table]

    def _row(self, r: Any) -> dict[str, Any]:
        j = dict(r["j"])
        data = {k: v for k, v in j.items() if k not in GOVERNANCE}
        row: dict[str, Any] = {
            "id": j["id"],
            "version": j["version"],
            "status": j["status"],
            "release": j["release"],
            "data": data,
            "ai_drafted": j["ai_drafted"],
            "source_name": j["source_name"],
            "source_url": j["source_url"],
            "source_url_opened": j["source_url_opened"],
            "checked_by": r["checked_by_n"],
            "checked_on": j["checked_on"],
            "approved_by": r["approved_by_n"],
            "approved_at": j["approved_at"],
            "rejected_reason": j["rejected_reason"],
            "created_by": r["created_by_n"],
            "created_at": j["created_at"],
        }
        # Authorship for the four-eyes check; removed again before the row leaves the service.
        row["_authors"] = {j["created_by"], j["updated_by"], *(j.get("editors") or [])}
        return row

    @staticmethod
    def public(table: str, row: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in row.items() if not k.startswith("_")}
        out["table"] = table
        out["validation"] = validation_of(table, out)
        return out

    async def _fetch(
        self, conn: AsyncConnection, table: str, rid: str, version: int, lock: bool = False
    ) -> dict[str, Any]:
        sql = _SELECT.format(table=table) + " WHERE t.id = :i AND t.version = :v"
        res = await conn.execute(
            text(sql + (" FOR UPDATE OF t" if lock else "")), {"i": rid, "v": version}
        )
        r = res.mappings().first()
        if r is None:
            raise ApiError(404, "NOT_FOUND")
        return self._row(r)

    # ---- reads -------------------------------------------------------------------------

    async def list_rows(
        self,
        table: str,
        *,
        status: str | None,
        release: str | None,
        q: str | None,
        cursor: str | None,
        limit: int,
    ) -> Page:
        self.check_table(table)
        after = _uncursor(cursor)
        where = ["TRUE"]
        args: dict[str, Any] = {"lim": limit + 1}
        if status:
            where.append("t.status = :s")
            args["s"] = status
        if release:
            where.append("t.release = :r")
            args["r"] = release
        if q:
            where.append("t.id ILIKE :q")
            args["q"] = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        if after and len(after) == 2:
            where.append("(t.id, t.version) > (:ci, :cv)")
            args["ci"], args["cv"] = _cursor_vals(after, (str, int))
        sql = (
            _SELECT.format(table=table)
            + " WHERE "
            + " AND ".join(where)
            + " ORDER BY t.id, t.version LIMIT :lim"
        )
        with db_errors():
            async with self.engine.connect() as conn:
                rows = [self._row(r) for r in (await conn.execute(text(sql), args)).mappings()]
        more = len(rows) > limit
        rows = rows[:limit]
        items = [self.public(table, r) for r in rows]
        nxt = _cursor(rows[-1]["id"], rows[-1]["version"]) if more and rows else None
        return Page(items, nxt)

    async def versions(self, table: str, rid: str) -> list[dict[str, Any]]:
        self.check_table(table)
        sql = _SELECT.format(table=table) + " WHERE t.id = :i ORDER BY t.version DESC"
        async with self.engine.connect() as conn:
            rows = [self._row(r) for r in (await conn.execute(text(sql), {"i": rid})).mappings()]
        if not rows:
            raise ApiError(404, "NOT_FOUND")
        return [self.public(table, r) for r in rows]

    # ---- drafts ------------------------------------------------------------------------

    def _check_input(self, table: str, data: dict[str, Any], types: dict[str, str]) -> None:
        unknown = [k for k in data if k not in types and k != "id"]
        if unknown:
            raise ApiError(422, "VALIDATION_ERROR", _fields(("data.*", "extra_forbidden")))

    async def _write_draft(
        self,
        conn: AsyncConnection,
        table: str,
        rid: str,
        content: dict[str, Any],
        gov: dict[str, Any],
        admin: Admin,
        latest: Any,
    ) -> tuple[int, bool]:
        """Insert a new draft version, or update the open draft. Returns (version, inserted)."""
        types = await self._column_types(conn, table)
        cols = {**content, **gov}
        marks = {c: f"CAST(:{c} AS {types.get(c) or self._gov_type(c)})" for c in cols}
        params = {
            c: json.dumps(v) if types.get(c) in ("jsonb", "json") else v for c, v in cols.items()
        }
        if latest is not None and latest["status"] == "draft":
            sets = ", ".join(f"{_quote(c)} = {m}" for c, m in marks.items())
            await conn.execute(
                text(
                    f"UPDATE {table} SET {sets}, updated_by = :_by "  # noqa: S608
                    "WHERE id = :_id AND version = :_v"
                ),
                {**params, "_by": admin.id, "_id": rid, "_v": latest["version"]},
            )
            return int(latest["version"]), False
        version = int(latest["version"]) + 1 if latest is not None else 1
        names = ", ".join(_quote(c) for c in cols)
        await conn.execute(
            text(
                f"INSERT INTO {table} (id, version, created_by, updated_by, {names}) "  # noqa: S608
                f"VALUES (:_id, :_v, :_by, :_by, {', '.join(marks.values())})"
            ),
            {**params, "_id": rid, "_v": version, "_by": admin.id},
        )
        return version, True

    @staticmethod
    def _gov_type(col: str) -> str:
        return {
            "release": "text",
            "ai_drafted": "boolean",
            "source_name": "text",
            "source_url": "text",
            "content_sha": "text",
        }[col]

    async def _latest(self, conn: AsyncConnection, table: str, rid: str) -> Any:
        res = await conn.execute(
            text(
                f"SELECT version, status, content_sha, release, source_name, source_url, "  # noqa: S608
                f"ai_drafted, to_jsonb(t) AS j FROM {table} t WHERE id = :i "
                "ORDER BY version DESC LIMIT 1 FOR UPDATE"
            ),
            {"i": rid},
        )
        return res.mappings().first()

    async def save(
        self,
        table: str,
        rid: str | None,
        admin: Admin,
        *,
        data: dict[str, Any],
        release: str | None,
        source_name: str | None,
        source_url: str | None,
        ai_drafted: bool | None,
        base_version: int | None,
    ) -> dict[str, Any]:
        """`rid` None creates (id from data.id); otherwise edits row `rid`."""
        self.check_table(table)
        creating = rid is None
        if creating:
            rid = data.get("id")
            if not isinstance(rid, str) or not _ID.match(rid):
                raise ApiError(422, "VALIDATION_ERROR", _fields(("data.id", "invalid")))
        elif data.get("id") not in (None, rid):
            raise ApiError(422, "VALIDATION_ERROR", _fields(("data.id", "mismatch")))
        assert rid is not None
        if release is not None and release not in RELEASES:
            raise ApiError(422, "VALIDATION_ERROR", _fields(("release", "enum")))
        with tracer.start_as_current_span("kb.save") as span, db_errors():
            span.set_attribute("kb.table", table)
            async with self.engine.begin() as conn:
                types = await self._column_types(conn, table)
                self._check_input(table, data, types)
                latest = await self._latest(conn, table, rid)
                if creating and latest is not None:
                    raise ApiError(409, "STATE_CONFLICT")
                if not creating and latest is None:
                    raise ApiError(404, "NOT_FOUND")
                if base_version is not None and (
                    latest is None or base_version != latest["version"]
                ):
                    raise ApiError(409, "STATE_CONFLICT")
                base = (
                    {k: v for k, v in latest["j"].items() if k in types}
                    if latest is not None
                    else {}
                )
                content = {**base, **{k: v for k, v in data.items() if k != "id"}}
                name = source_name if source_name is not None else (latest or {}).get("source_name")
                url = source_url if source_url is not None else (latest or {}).get("source_url")
                ai = (
                    ai_drafted if ai_drafted is not None else bool((latest or {}).get("ai_drafted"))
                )
                rel = release or (latest or {}).get("release") or self.release
                cols = {k: _as_text(v) for k, v in content.items()}
                problems, _ = _scan(table, rid, cols, url)
                if problems:
                    bad = sorted({c for c in cols if any(f" {c} of " in p for p in problems)})
                    raise ApiError(
                        422,
                        "VALIDATION_ERROR",
                        _fields(*[(f"data.{c}", "text_pattern") for c in bad or ["*"]]),
                    )
                gov = {
                    "release": rel,
                    "ai_drafted": ai,
                    "source_name": name,
                    "source_url": url,
                    "content_sha": _sha(content, name, url, ai),
                }
                version, inserted = await self._write_draft(
                    conn, table, rid, content, gov, admin, latest
                )
                await audit(
                    conn,
                    actor_id=admin.id,
                    actor=admin.username,
                    action="kb_edit",
                    table=table,
                    row_id=rid,
                    version=version,
                    detail={
                        "created_row": creating,
                        "new_version": inserted,
                        "fields": sorted(k for k in data if k != "id"),
                    },
                )
                row = await self._fetch(conn, table, rid, version)
        return self.public(table, row)

    # ---- approve / reject --------------------------------------------------------------

    async def approve(
        self,
        table: str,
        rid: str,
        version: int,
        admin: Admin,
        *,
        checked_on: date,
        note: str | None,
        cleared: list[str],
    ) -> tuple[dict[str, Any], int]:
        self.check_table(table)
        if checked_on > self.clock().date():
            raise ApiError(422, "VALIDATION_ERROR", _fields(("checked_on", "future_date")))
        with tracer.start_as_current_span("kb.approve") as span, db_errors():
            span.set_attribute("kb.table", table)
            async with self.engine.begin() as conn:
                row = await self._fetch(conn, table, rid, version, lock=True)
                if row["status"] != "draft":
                    raise ApiError(409, "STATE_CONFLICT")
                if str(admin.id) in row["_authors"]:
                    raise ApiError(403, "SELF_APPROVAL")
                check = validation_of(table, self.public(table, row))
                if check["errors"]:
                    raise ApiError(
                        422,
                        "VALIDATION_ERROR",
                        {**_fields(("data", "validation")), "errors": check["errors"]},
                    )
                needed = sorted({w["code"] for w in check["blocking_warnings"]})
                missing = [c for c in needed if c not in cleared]
                if missing:
                    raise ApiError(
                        422,
                        "WARNINGS_NOT_CLEARED",
                        {"required": needed, "warnings": check["blocking_warnings"]},
                    )
                await audit(
                    conn,
                    actor_id=admin.id,
                    actor=admin.username,
                    action="kb_approve",
                    table=table,
                    row_id=rid,
                    version=version,
                    detail={
                        "cleared_warnings": needed,
                        "checked_on": checked_on.isoformat(),
                        **({"note": note} if note else {}),
                    },
                )
                await conn.execute(
                    text(
                        f"UPDATE {table} SET status = 'approved', approved_by = :a, "  # noqa: S608
                        "checked_by = :a, checked_on = :d, source_url_opened = true "
                        "WHERE id = :i AND version = :v AND status = 'draft'"
                    ),
                    {"a": admin.id, "d": checked_on, "i": rid, "v": version},
                )
                snap = (
                    await conn.execute(
                        text(
                            f"SELECT kb_version_from FROM {table} "  # noqa: S608
                            "WHERE id = :i AND version = :v"
                        ),
                        {"i": rid, "v": version},
                    )
                ).scalar_one()
                row = await self._fetch(conn, table, rid, version)
        return self.public(table, row), int(snap)

    async def reject(
        self, table: str, rid: str, version: int, admin: Admin, reason: str
    ) -> dict[str, Any]:
        self.check_table(table)
        with tracer.start_as_current_span("kb.reject") as span, db_errors():
            span.set_attribute("kb.table", table)
            async with self.engine.begin() as conn:
                row = await self._fetch(conn, table, rid, version, lock=True)
                if row["status"] != "draft":
                    raise ApiError(409, "STATE_CONFLICT")
                if str(admin.id) in row["_authors"]:
                    raise ApiError(403, "SELF_APPROVAL")
                await conn.execute(
                    text(
                        f"UPDATE {table} SET status = 'rejected', rejected_reason = :r "  # noqa: S608
                        "WHERE id = :i AND version = :v AND status = 'draft'"
                    ),
                    {"r": reason, "i": rid, "v": version},
                )
                await audit(
                    conn,
                    actor_id=admin.id,
                    actor=admin.username,
                    action="kb_reject",
                    table=table,
                    row_id=rid,
                    version=version,
                    detail={"reason": reason},
                )
                row = await self._fetch(conn, table, rid, version)
        return self.public(table, row)

    # ---- import ------------------------------------------------------------------------

    async def _known_ids(self, conn: AsyncConnection, sheet: Sheet) -> dict[str, set[str]]:
        """Approved IDs of the sheets this sheet refers to (ADR-0008)."""
        wanted = {k for ref in sheet.refs for k in ref.kinds}
        known: dict[str, set[str]] = {}
        for s in SHEETS:
            if s.kind in wanted and s.table != sheet.table:
                res = await conn.execute(
                    text(f"SELECT id FROM {s.table} WHERE status = 'approved'")
                )  # noqa: S608
                known.setdefault(s.kind, set()).update(r[0] for r in res)
        return known

    async def import_csv(
        self,
        table: str,
        raw: bytes,
        admin: Admin,
        *,
        release: str | None,
        dry_run: bool,
        max_bytes: int,
    ) -> dict[str, Any]:
        self.check_table(table)
        release = release or self.release
        if release not in RELEASES:
            raise ApiError(422, "VALIDATION_ERROR", _fields(("release", "enum")))
        if len(raw) > max_bytes:
            raise ApiError(413, "PAYLOAD_TOO_LARGE")
        sheet = SHEET_BY_TABLE.get(table)
        if sheet is None:
            raise ApiError(422, "VALIDATION_ERROR", _fields(("table", "no_sheet")))
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ApiError(422, "VALIDATION_ERROR", _fields(("file", "not_utf8"))) from None
        if "\x00" in body:
            raise ApiError(422, "VALIDATION_ERROR", _fields(("file", "nul_character")))
        with tracer.start_as_current_span("kb.import") as span, db_errors():
            span.set_attribute("kb.table", table)
            span.set_attribute("kb.dry_run", dry_run)
            problems: list[str] = []
            parsed = parse_sheet(sheet, body, problems)
            if parsed is None:
                raise ApiError(
                    422, "VALIDATION_ERROR", {**_fields(("file", "bad_csv")), "problems": problems}
                )
            tables = {table: parsed}
            async with self.engine.begin() as conn:
                known = await self._known_ids(conn, sheet)
                blocking: list[tuple[str, str, str]] = []
                problems += run_checks(tables, release, known, blocking)
                report = await self._import_rows(
                    conn, parsed, problems, blocking, release, admin, dry_run
                )
                await audit(
                    conn,
                    actor_id=admin.id,
                    actor=admin.username,
                    action="kb_import",
                    table=table,
                    detail={
                        "release": release,
                        "dry_run": dry_run,
                        **{k: report[k] for k in ("created", "unchanged", "failed")},
                    },
                )
        span.set_attribute("kb.rows", len(report["rows"]))
        return report

    async def _import_rows(
        self,
        conn: AsyncConnection,
        t: Table,
        problems: list[str],
        blocking: list[tuple[str, str, str]],
        release: str,
        admin: Admin,
        dry_run: bool,
    ) -> dict[str, Any]:
        table = t.sheet.table
        lines: list[tuple[int, str]] = [
            (i + 2, t.row_id(r))
            for i, r in enumerate(t.rows)
            if not (t.sheet.skip and t.sheet.skip(r))
        ]
        ids = {rid for _, rid in lines}
        errors: dict[str, list[str]] = {}
        loose: list[str] = []
        for p in problems:
            hit = {tok.rstrip(".") for tok in _TOKEN.findall(p)} & ids
            for rid in hit:
                errors.setdefault(rid, []).append(p)
            if not hit:
                loose.append(p)
        warn: dict[str, list[dict[str, str]]] = {}
        for rid, col, code in blocking:
            warn.setdefault(rid, []).append({"code": code, "field": col})
        content = dict(build_rows(tables_of(t), release)[table]) if not loose else {}
        out: list[dict[str, Any]] = []
        counts = {"created": 0, "unchanged": 0, "failed": 0}
        for line, rid in lines:
            validation = {
                "ok": rid not in errors and not loose,
                "errors": errors.get(rid, []),
                "warnings": [],
                "blocking_warnings": warn.get(rid, []),
            }
            result = "failed"
            if validation["ok"] and rid in content:
                result = await self._import_one(conn, table, rid, content[rid], admin, dry_run)
            counts["created" if result == "created" else result] += 1
            out.append({"line": line, "id": rid, "result": result, "validation": validation})
        report: dict[str, Any] = {"table": table, "dry_run": dry_run, **counts, "rows": out}
        if loose:
            report["problems"] = loose
        return report

    async def _import_one(
        self,
        conn: AsyncConnection,
        table: str,
        rid: str,
        row: dict[str, Any],
        admin: Admin,
        dry_run: bool,
    ) -> str:
        latest = await self._latest(conn, table, rid)
        if (
            latest is not None
            and latest["content_sha"] == row["content_sha"]
            and latest["status"] != "rejected"
        ):
            return "unchanged"
        if dry_run:
            return "created"
        gov_names = ("release", "ai_drafted", "source_name", "source_url", "content_sha")
        gov = {k: row[k] for k in gov_names}
        content = {k: v for k, v in row.items() if k not in gov_names}
        await self._write_draft(conn, table, rid, content, gov, admin, latest)
        return "created"

    # ---- audit log ---------------------------------------------------------------------

    async def audit_page(self, cursor: str | None, limit: int) -> Page:
        after = _uncursor(cursor)
        args: dict[str, Any] = {"lim": limit + 1}
        where = ""
        if after and len(after) == 1:
            where = "WHERE id < :c"
            args["c"] = _cursor_vals(after, (int,))[0]
        async with self.engine.connect() as conn:
            res = await conn.execute(
                text(
                    "SELECT id, at, actor, action, target_table, target_id, target_version, detail "
                    f"FROM audit_log {where} ORDER BY id DESC LIMIT :lim"  # noqa: S608
                ),
                args,
            )
            rows = res.mappings().all()
        more = len(rows) > limit
        rows = rows[:limit]
        items = [
            {
                "at": r["at"],
                "actor": r["actor"],
                "action": r["action"],
                "target": "/".join(
                    str(x)
                    for x in (r["target_table"], r["target_id"], r["target_version"])
                    if x is not None
                ),
                "detail": r["detail"],
            }
            for r in rows
        ]
        return Page(items, _cursor(rows[-1]["id"]) if more and rows else None)


def tables_of(t: Table) -> dict[str, Table]:
    return {t.sheet.table: t}
