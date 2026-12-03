# One image for the API and the worker. Dev dependencies and tests are included so integration tests that must run
# inside the Docker network (sandbox, worker) can run here too.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
# The Python playwright package's bundled Node needs libatomic; the worker only connects to remote browsers.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project
COPY src ./src
COPY benchmark ./benchmark
COPY migrations ./migrations
COPY alembic.ini ./
COPY tests ./tests
RUN uv sync --frozen
ARG GIT_SHA=unknown
ENV QA_GIT_SHA=$GIT_SHA
ENV PATH=/app/.venv/bin:$PATH
