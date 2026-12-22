"""KB CSV loader: `python -m app.kb.load content/wave1 --release R1` (YAA-59, ADR-0008).

Reads every sheet in the folder, runs ALL load checks first (app.kb.checks) and only then writes,
in one transaction, every row as a **draft**. The approval trigger refuses anything else, and so
does this code: it never sets `status` on insert.

* An unchanged row (same content hash) is a no-op.
* A changed row whose latest version is a draft updates that draft; one whose latest version is
  approved or superseded becomes a new draft version. An approved row is never touched.
* `--approve-all-as <fact_checker>` is for local testing only. It approves what it just loaded
  as that user, writing the audit rows the database requires, and refuses when APP_ENV is prod
  (or unset: the safe default, as in app.config).

Database: DATABASE_URL_ADMIN (the app_admin role). Author of the drafts: --author or
KB_LOADER_AUTHOR, an active admin_user. No secret value is ever printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
from opentelemetry import trace

from app.db.dsn import libpq_url
from app.kb.checks import Table, read_dir, run_checks
from app.kb.spec import NOT_LOADED, Content, Row, Sheet, source_url_of

tracer = trace.get_tracer("app.kb.load")

DEFAULT_MAX_BYTES = 2_097_152
RELEASES = ("R1", "R2")


class LoadError(Exception):
    """A problem that stops the load. `lines` are printed one per line."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__("\n".join(lines))
        self.lines = lines


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)
    counts: dict[str, dict[str, int]] = field(default_factory=dict)  # table -> action -> n
    not_loaded: dict[str, str] = field(default_factory=dict)
    not_stored: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # file -> rows read but not loaded because another sheet holds them (pathway_steps 101+).
    skipped: dict[str, int] = field(default_factory=dict)
    approved: int = 0

    @property
    def total_rows(self) -> int:
        return sum(sum(c.values()) for c in self.counts.values())


# --------------------------------------------------------------------------------------------
# Rows


def _bool(cell: str) -> bool:
    return cell.strip().lower() in ("true", "yes", "1")


def _sha(content: Content, sheet: Sheet, r: Row) -> str:
    body = {
        "c": content,
        "source_name": r.get("source_name", "").strip(),
        "source_url": source_url_of(r),
        "ai_drafted": _bool(r.get("ai_drafted", "false")),
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build_rows(tables: dict[str, Table], release: str) -> dict[str, list[tuple[str, Content]]]:
    """table -> [(id, columns)] with governance columns filled. Drafts only, by construction."""
    out: dict[str, list[tuple[str, Content]]] = {}
    for name, t in tables.items():
        rows: list[tuple[str, Content]] = []
        for r in t.rows:
            if t.sheet.skip and t.sheet.skip(r):
                continue
            content = t.sheet.to_row(r)
            gov: Content = {
                "release": release,
                "ai_drafted": _bool(r.get("ai_drafted", "false")),
                "source_name": r.get("source_name", "").strip() or None,
                "source_url": source_url_of(r),
                "content_sha": _sha(content, t.sheet, r),
            }
            rows.append((t.row_id(r), {**content, **gov}))
        out[name] = rows
    return out


# --------------------------------------------------------------------------------------------
# Database


def _cast(sheet: Sheet, col: str) -> str:
    if col in sheet.array_cols or col in ("eligible_12th_groups", "applies_to_stages"):
        return "%s::text[]"
    return "%s"


def _author_id(cur: psycopg.Cursor[Any], username: str, *, approver: bool = False) -> str:
    cur.execute(
        "SELECT id, roles FROM admin_user WHERE lower(username) = lower(%s) AND active",
        (username,),
    )
    row = cur.fetchone()
    if row is None:
        what = "fact checker" if approver else "author"
        raise LoadError([f"The {what} {username!r} is not an active admin user. Create it first."])
    roles = set(row[1])
    if approver and "fact_checker" not in roles:
        raise LoadError([f"{username!r} is not a fact_checker, so cannot approve."])
    if not approver and not roles & {"editor", "fact_checker", "admin"}:
        raise LoadError([f"{username!r} has no role that may author KB rows."])
    return str(row[0])


def approved_ids(conn: psycopg.Connection[Any], sheets: tuple[Sheet, ...]) -> dict[str, set[str]]:
    """IDs already approved in the database, so references may point at them (ADR-0008)."""
    known: dict[str, set[str]] = {}
    with conn.cursor() as cur:
        for s in sheets:
            cur.execute(f"SELECT id FROM {s.table} WHERE status = 'approved'")  # noqa: S608
            known.setdefault(s.kind, set()).update(r[0] for r in cur.fetchall())
    return known


def write_rows(
    conn: psycopg.Connection[Any],
    rows: dict[str, list[tuple[str, Content]]],
    sheets: dict[str, Sheet],
    author: str,
    report: Report,
    approve_as: str | None,
) -> None:
    """Insert/update drafts, audit them, optionally approve. One transaction (the caller's)."""
    with conn.cursor() as cur:
        author_id = _author_id(cur, author)
        approver_id = _author_id(cur, approve_as, approver=True) if approve_as else None
        if approver_id and approver_id == author_id:
            raise LoadError(
                [f"{approve_as!r} is also the author. The approver must be a different person."]
            )
        touched: list[tuple[str, str, int]] = []
        for table, items in rows.items():
            sheet = sheets[table]
            counts = report.counts.setdefault(
                table, {"new": 0, "new_version": 0, "updated": 0, "unchanged": 0}
            )
            for rid, content in items:
                cur.execute(
                    f"SELECT version, status, content_sha FROM {table} "  # noqa: S608
                    "WHERE id = %s ORDER BY version DESC LIMIT 1",
                    (rid,),
                )
                latest = cur.fetchone()
                if latest and latest[2] == content["content_sha"] and latest[1] != "rejected":
                    counts["unchanged"] += 1
                    if latest[1] == "draft":
                        touched.append((table, rid, latest[0]))
                    continue
                if latest and latest[1] == "draft":
                    sets = ", ".join(f"{c} = {_cast(sheet, c)}" for c in content)
                    cur.execute(
                        f"UPDATE {table} SET {sets}, updated_by = %s "  # noqa: S608
                        "WHERE id = %s AND version = %s",
                        (*content.values(), author_id, rid, latest[0]),
                    )
                    counts["updated"] += 1
                    touched.append((table, rid, latest[0]))
                    continue
                version = latest[0] + 1 if latest else 1
                cols = ["id", "version", "created_by", "updated_by", *content]
                marks = ", ".join(["%s", "%s", "%s", "%s", *(_cast(sheet, c) for c in content)])
                cur.execute(
                    f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({marks})",  # noqa: S608
                    (rid, version, author_id, author_id, *content.values()),
                )
                counts["new_version" if latest else "new"] += 1
                touched.append((table, rid, version))
        for table, items in rows.items():
            c = report.counts.get(table, {})
            cur.execute(
                "INSERT INTO audit_log (actor_admin_id, actor, action, target_table, detail) "
                "VALUES (%s, %s, 'kb_import', %s, %s)",
                (author_id, author, table, json.dumps({"rows": len(items), **c})),
            )
        if approver_id and approve_as:
            for table, rid, version in touched:
                cur.execute(
                    "INSERT INTO audit_log (actor_admin_id, actor, action, target_table, "
                    "target_id, target_version, detail) "
                    "VALUES (%s, %s, 'kb_approve', %s, %s, %s, %s)",
                    (
                        approver_id,
                        approve_as,
                        table,
                        rid,
                        version,
                        json.dumps({"via": "app.kb.load --approve-all-as (dev only)"}),
                    ),
                )
                cur.execute(
                    f"UPDATE {table} SET status = 'approved', approved_by = %s, "  # noqa: S608
                    "checked_by = %s, checked_on = %s, source_url_opened = true "
                    "WHERE id = %s AND version = %s AND status = 'draft'",
                    (approver_id, approver_id, date.today(), rid, version),
                )
                report.approved += 1


# --------------------------------------------------------------------------------------------
# Orchestration


def load(
    directory: Path,
    release: str,
    database_url: str | None,
    *,
    author: str | None = None,
    approve_as: str | None = None,
    app_env: str = "prod",
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> Report:
    """Check, then write. With `database_url=None` it only checks (a dry run).

    Raises LoadError if anything is wrong; nothing has been written in that case.
    """
    with tracer.start_as_current_span("kb.load") as span:
        span.set_attribute("kb.release", release)
        span.set_attribute("kb.dry_run", database_url is None)
        if approve_as and app_env not in ("dev", "test"):
            raise LoadError(
                [
                    "--approve-all-as is for local testing only and is refused when APP_ENV=prod "
                    "(it needs APP_ENV=dev or test)."
                ]
            )
        if approve_as and database_url is None:
            raise LoadError(
                ["--approve-all-as needs a database; it cannot be used with --dry-run."]
            )
        if release not in RELEASES:
            raise LoadError([f"--release must be one of {', '.join(RELEASES)}."])

        report = Report()
        tables, unloaded = read_dir(directory, max_bytes, report.problems)
        sheets = {t.sheet.table: t.sheet for t in tables.values()}
        report.not_loaded = {f: NOT_LOADED[f] for f in unloaded}
        report.not_stored = {s.file: s.dropped for s in sheets.values() if s.dropped}
        report.skipped = {
            t.sheet.file: n
            for t in tables.values()
            if t.sheet.skip and (n := sum(1 for r in t.rows if t.sheet.skip(r)))
        }

        conn: psycopg.Connection[Any] | None = None
        try:
            if database_url is not None:
                conn = psycopg.connect(libpq_url(database_url))
                known = approved_ids(conn, tuple(sheets.values()))
                conn.rollback()
            else:
                known = {}
            report.problems.extend(run_checks(tables, release, known))
            span.set_attribute("kb.problems", len(report.problems))
            if report.problems:
                raise LoadError(report.problems)

            rows = build_rows(tables, release)
            if conn is None:
                for table, items in rows.items():
                    report.counts[table] = {"checked": len(items)}
                return report
            try:
                write_rows(conn, rows, sheets, author or "", report, approve_as)
                conn.commit()
            except BaseException:
                conn.rollback()
                report.counts.clear()
                raise
            span.set_attribute("kb.rows", report.total_rows)
            return report
        except psycopg.Error as e:
            # Name the database's own message (no row values are in it for these constraints).
            raise LoadError([f"The database refused the load; nothing was written: {e}"]) from e
        finally:
            if conn is not None:
                conn.close()


def format_report(report: Report, dry_run: bool) -> str:
    lines = []
    verb = (
        "checked"
        if dry_run
        else "loaded as drafts" + (", then approved" if report.approved else "")
    )
    for table, c in report.counts.items():
        parts = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in c.items() if n)
        lines.append(f"  {table}: {parts or 'nothing to do'}")
    lines.insert(0, f"0 problems. {verb}:")
    if report.approved:
        lines.append(f"  approved {report.approved} rows (dev testing only)")
    for f, why in report.not_loaded.items():
        lines.append(f"  not loaded: {f} ({why})")
    for f, n in report.skipped.items():
        lines.append(f"  skipped {n} row(s) of {f}: copies of action_templates.csv lines")
    for f, cols in report.not_stored.items():
        lines.append(
            f"  not stored from {f}: {', '.join(cols)} (no column for them, by decision: ADR-0013)"
        )  # noqa: E501
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.kb.load", description=__doc__.split("\n")[0])
    p.add_argument("directory", type=Path, help="folder of KB CSV sheets, e.g. content/wave1")
    p.add_argument("--release", required=True, choices=RELEASES)
    p.add_argument(
        "--author",
        default=os.environ.get("KB_LOADER_AUTHOR"),
        help="admin username that owns the drafts (default: $KB_LOADER_AUTHOR)",
    )
    p.add_argument("--dry-run", action="store_true", help="run the checks only; no database needed")
    p.add_argument(
        "--approve-all-as",
        metavar="FACT_CHECKER",
        dest="approve_as",
        help="DEV ONLY: approve everything just loaded as this fact checker. "
        "Refused when APP_ENV=prod",
    )
    args = p.parse_args(argv)

    app_env = os.environ.get("APP_ENV", "prod")
    url = None if args.dry_run else os.environ.get("DATABASE_URL_ADMIN")
    try:
        if not args.dry_run:
            if not url:
                raise LoadError(["DATABASE_URL_ADMIN is not set. (Use --dry-run to only check.)"])
            if not args.author:
                raise LoadError(["Name the draft author: --author <username> or KB_LOADER_AUTHOR."])
        report = load(
            args.directory,
            args.release,
            url,
            author=args.author,
            approve_as=args.approve_as,
            app_env=app_env,
            max_bytes=int(os.environ.get("MAX_IMPORT_BYTES", DEFAULT_MAX_BYTES)),
        )
    except LoadError as e:
        print(f"{len(e.lines)} problem(s). Nothing was written.", file=sys.stderr)
        for line in e.lines:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(format_report(report, args.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
