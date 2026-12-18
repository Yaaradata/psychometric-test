"""0006 grants

Runs db/migrations/0006_grants.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0006"
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0006_grants.up.sql")


def downgrade() -> None:
    run_sql_file("0006_grants.down.sql")
