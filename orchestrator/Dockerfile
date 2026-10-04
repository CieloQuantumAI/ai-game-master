# Dev-convenience image for docker-compose. Builds from the repo's single root
# pyproject.toml, so this image also carries the agent's dependencies
# (livekit-agents et al) even though the orchestrator doesn't import them --
# see DECISIONS.md ("Python packaging") for why the repo uses one pyproject
# instead of splitting agent/orchestrator into separate packages. Fine for a
# single-room mini PC; a leaner split image is a reasonable future optimization
# if image size/build time ever becomes a problem.
FROM python:3.13-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY orchestrator ./orchestrator
COPY rooms ./rooms

ENV ORCHESTRATOR_HOST=0.0.0.0
ENV ORCHESTRATOR_PORT=8000
EXPOSE 8000

CMD ["uv", "run", "uvicorn", "orchestrator.app:app", "--host", "0.0.0.0", "--port", "8000"]
