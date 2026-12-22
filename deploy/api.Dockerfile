# Build context: the repo root (docker-compose.yml), so the image can hold prompts/ as well as
# api/. What goes into the context is limited by deploy/api.Dockerfile.dockerignore.
FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /srv
COPY api/pyproject.toml ./
COPY api/app ./app
RUN pip install --no-cache-dir .
# Prompt files, loaded and hashed once at startup (ai-call-design §8). The build fails here if the
# folder is missing, and the app refuses to start if a prompt it needs is missing.
COPY prompts/ /srv/prompts/
RUN test -f /srv/prompts/README.md
ENV PROMPTS_DIR=/srv/prompts
USER 10001
EXPOSE 8000
# Access log off on purpose (C9); the app logs one redacted JSON line per request.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-access-log"]
