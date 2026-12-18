"""0004 session_flow

Runs db/migrations/0004_session_flow.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0004"
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0004_session_flow.up.sql")


def downgrade() -> None:
    run_sql_file("0004_session_flow.down.sql")
