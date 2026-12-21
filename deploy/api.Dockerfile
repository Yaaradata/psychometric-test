# Build context: ./api (needs api/pyproject.toml and api/app from YAA-54).
FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /srv
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .
USER 10001
EXPOSE 8000
# Access log off on purpose (C9); the app logs one redacted JSON line per request.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-access-log"]
