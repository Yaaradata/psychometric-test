"""0009 metric views

Runs db/migrations/0009_metric_views.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0009"
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0009_metric_views.up.sql")


def downgrade() -> None:
    run_sql_file("0009_metric_views.down.sql")
