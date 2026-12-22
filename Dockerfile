FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/decider ./src/decider
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13-slim
# Security updates the base image does not have yet; APT_REFRESH (a date) renews this layer.
ARG APT_REFRESH
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall --yes pip \
 && useradd --system --no-create-home --uid 10047 decider
COPY --from=build /app/.venv /app/.venv
USER decider
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
EXPOSE 47850
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD \
  ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT') or 47850}/health\", timeout=4)"]
CMD ["decider"]
