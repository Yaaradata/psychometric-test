"""0010 KB sheet gaps (ADR-0013, YAA-104)

Runs db/migrations/0010_kb_sheet_gaps.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0010"
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0010_kb_sheet_gaps.up.sql")


def downgrade() -> None:
    run_sql_file("0010_kb_sheet_gaps.down.sql")
