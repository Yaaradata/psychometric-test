"""0008 career second area required

Runs db/migrations/0008_career_second_area_required.up.sql / .down.sql.
"""
from sqlfile import run_sql_file  # db/alembic/sqlfile.py (on sys.path via alembic.ini)

revision = "0008"
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0008_career_second_area_required.up.sql")


def downgrade() -> None:
    run_sql_file("0008_career_second_area_required.down.sql")
