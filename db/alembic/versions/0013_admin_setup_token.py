"""0013 admin_setup_token (YAA-180)

Runs db/migrations/0013_admin_setup_token.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0013_admin_setup_token.up.sql")


def downgrade() -> None:
    run_sql_file("0013_admin_setup_token.down.sql")
