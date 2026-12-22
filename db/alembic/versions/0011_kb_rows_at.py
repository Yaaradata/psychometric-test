"""0011 kb_rows_at (YAA-60)

Runs db/migrations/0011_kb_rows_at.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0011"
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0011_kb_rows_at.up.sql")


def downgrade() -> None:
    run_sql_file("0011_kb_rows_at.down.sql")
