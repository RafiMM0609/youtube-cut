# Enterprise Multi-Stage Dockerfile using Astral uv
FROM python:3.11-slim AS base

# Install uv from official pre-built image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Install system dependencies & broadcast FFmpeg
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-liberation \
    fontconfig \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Optimize uv for container environments
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# Install dependencies with frozen lockfile (cached Docker layer)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# Copy project source and install project package
COPY autoclip/ autoclip/
COPY README.md .
RUN uv sync --frozen --no-dev

# Put virtual environment in PATH
ENV PATH="/app/.venv/bin:$PATH"

# Create output and scratch temp directories
RUN mkdir -p /app/output /app/temp

ENV AUTOCLIP_OUTPUT_DIR=/app/output
ENV AUTOCLIP_TEMP_DIR=/app/temp

ENTRYPOINT ["uv", "run", "autoclip"]
CMD ["--help"]
