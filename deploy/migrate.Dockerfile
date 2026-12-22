FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin migrate
WORKDIR /work
COPY db/requirements-dev.txt /tmp/req.txt
# alembic + psycopg only (drop pytest from the runtime image)
RUN grep -vi '^pytest' /tmp/req.txt > /tmp/req-run.txt && pip install --no-cache-dir -r /tmp/req-run.txt
# The KB loader (api/app/kb) and content/wave1 for KB_SEED=wave1 (dev/test only).
COPY api/pyproject.toml /tmp/api/pyproject.toml
COPY api/app /tmp/api/app
RUN pip install --no-cache-dir /tmp/api && rm -rf /tmp/api
COPY content/wave1/ /work/content/wave1/
COPY db/ /work/db/
USER migrate
CMD ["python", "/work/db/ops/migrate_and_seed.py"]
