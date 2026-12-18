"""0003 kb

Runs db/migrations/0003_kb.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0003"
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0003_kb.up.sql")


def downgrade() -> None:
    run_sql_file("0003_kb.down.sql")
