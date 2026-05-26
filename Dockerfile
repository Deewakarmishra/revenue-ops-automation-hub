# ============================================================
# RevenueOps Automation Hub — multi-stage image
# ============================================================

FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --upgrade pip && \
    pip install --prefix=/install .

# ============================================================
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/usr/local/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 revops \
    && useradd --uid 1000 --gid revops --shell /bin/bash --create-home revops

WORKDIR /app

COPY --from=builder /install /usr/local
COPY --chown=revops:revops src/ ./src/
COPY --chown=revops:revops workflows/ ./workflows/
COPY --chown=revops:revops data/sample/ ./data/sample/
COPY --chown=revops:revops alembic/ ./alembic/
COPY --chown=revops:revops alembic.ini ./alembic.ini

USER revops

EXPOSE 8000

ENTRYPOINT ["python", "-m", "revops_hub.cli.main"]
CMD ["serve"]
