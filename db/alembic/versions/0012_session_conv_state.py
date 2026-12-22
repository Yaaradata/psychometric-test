"""0012 session_conv_state (YAA-176)

Runs db/migrations/0012_session_conv_state.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0012"
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0012_session_conv_state.up.sql")


def downgrade() -> None:
    run_sql_file("0012_session_conv_state.down.sql")
