FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml /app/backend/pyproject.toml

RUN --mount=type=cache,target=/root/.cache/pip python -c "import pathlib,tomllib; project=tomllib.loads(pathlib.Path('/app/backend/pyproject.toml').read_text())['project']; pathlib.Path('/tmp/runtime.txt').write_text('\n'.join(project['dependencies']+project['optional-dependencies']['runtime']+project['optional-dependencies']['ingestion']))" \
    && pip install -r /tmp/runtime.txt

COPY src /app/backend/src
COPY resources /app/backend/resources
COPY migrations /app/backend/migrations

RUN pip install --no-cache-dir --no-deps -e "/app/backend" \
    && useradd --create-home --shell /bin/sh zhanggui \
    && mkdir -p /data/knowledge-artifacts /data/knowledge-uploads /run/worker-health \
    && chown -R zhanggui:zhanggui /app /data/knowledge-artifacts /data/knowledge-uploads /run/worker-health

USER zhanggui

EXPOSE 8000

ARG APP_REVISION=unknown
LABEL org.opencontainers.image.revision=$APP_REVISION

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"

CMD ["uvicorn", "zhanggui.main:app", "--host", "0.0.0.0", "--port", "8000"]
