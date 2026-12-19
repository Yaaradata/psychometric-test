FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin migrate
WORKDIR /work
COPY db/requirements-dev.txt /tmp/req.txt
# alembic + psycopg only (drop pytest from the runtime image)
RUN grep -vi '^pytest' /tmp/req.txt > /tmp/req-run.txt && pip install --no-cache-dir -r /tmp/req-run.txt
COPY db/ /work/db/
USER migrate
CMD ["python", "/work/db/ops/migrate_and_seed.py"]
