FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /lesson
RUN python -m pip install --no-cache-dir "kuma-defuzex[otlp]==0.3.10" "pypdf>=5,<7"
COPY evaluate.py preflight.py java_session.py local_model.py ./
COPY requirement.md my-agent.jar /workspace/
COPY studyforge/ /workspace/studyforge/
COPY samples/design-patterns.md /workspace/samples/
ENV OTEL_TRACES_EXPORTER=otlp OTEL_METRICS_EXPORTER=none OTEL_LOGS_EXPORTER=none PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "evaluate.py"]
