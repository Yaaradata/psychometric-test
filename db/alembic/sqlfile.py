"""Helper for revisions: run a db/migrations/*.sql file verbatim through the driver."""
from pathlib import Path

from alembic import op

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def run_sql_file(name: str) -> None:
    sql = (MIGRATIONS_DIR / name).read_text(encoding="utf-8")
    # Raw DB-API cursor with no parameters: no SQLAlchemy ':name' or driver '%' parsing,
    # same connection and transaction as the migration.
    cursor = op.get_bind().connection.cursor()
    try:
        cursor.execute(sql)
    finally:
        cursor.close()
