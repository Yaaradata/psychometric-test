"""0005 logs_ops

Runs db/migrations/0005_logs_ops.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0005"
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0005_logs_ops.up.sql")


def downgrade() -> None:
    run_sql_file("0005_logs_ops.down.sql")
