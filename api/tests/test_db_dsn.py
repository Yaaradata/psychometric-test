from app.db.dsn import libpq_url


def test_strips_driver_suffix() -> None:
    assert libpq_url("postgresql+psycopg://u:p@db:5432/x") == "postgresql://u:p@db:5432/x"
    assert libpq_url("postgres+psycopg://u:p@db/x") == "postgresql://u:p@db/x"


def test_leaves_plain_urls_alone() -> None:
    assert libpq_url("postgresql://u:p@db/x") == "postgresql://u:p@db/x"
    assert libpq_url("host=db dbname=x") == "host=db dbname=x"
