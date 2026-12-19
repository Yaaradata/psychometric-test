"""0002 admin_audit

Runs db/migrations/0002_admin_audit.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0002"
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0002_admin_audit.up.sql")


def downgrade() -> None:
    run_sql_file("0002_admin_audit.down.sql")
