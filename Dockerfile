FROM python:3.13-slim

LABEL org.opencontainers.image.title="penguin-etl"
LABEL org.opencontainers.image.description="ETL pipeline that summarizes Palmer Penguins body mass by species and island"
LABEL org.opencontainers.image.source="https://github.com/ianlpress/penguin-etl"
LABEL org.opencontainers.image.licenses="MIT"

COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /bin/uv

RUN useradd --create-home app

WORKDIR /app

# Dependency files first, so code changes don't reinstall the packages.
# Dev packages (pytest) are included so the tests can run inside the container too.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-cache

COPY src/ ./src/
COPY tests/ ./tests/
# The sample data is baked in, so the image runs even without mounting data/
COPY data/ ./data/

# output/ is where the results go: mount a host folder here so they outlive the container
RUN mkdir -p /app/output && chown app:app /app/output

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1

USER app

ENTRYPOINT ["python", "-m", "penguin_etl.pipeline"]
CMD ["--input", "data/penguins.csv", "--output", "output/penguin_summary.csv"]
