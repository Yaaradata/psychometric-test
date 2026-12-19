"""0007 career tie break

Runs db/migrations/0007_career_tie_break.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0007"
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0007_career_tie_break.up.sql")


def downgrade() -> None:
    run_sql_file("0007_career_tie_break.down.sql")
