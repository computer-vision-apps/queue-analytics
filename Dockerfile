FROM node:22-slim AS web-builder

WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src/ ./src/
COPY public/ ./public/
RUN npm run build

FROM python:3.12-slim AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && adduser --disabled-password --gecos "" appuser

WORKDIR /app
COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/requirements.lock.txt ./backend/requirements.lock.txt
COPY backend/src/ ./backend/src/
RUN python -c "from pathlib import Path; dev={'coverage','httpx2','httpcore2','iniconfig','librt','motmetrics','mypy','mypy_extensions','packaging','pandas','pathspec','pluggy','pygments','pytest','pytest-cov','python-dateutil','ruff','xmltodict'}; lines=[l for l in Path('backend/requirements.lock.txt').read_text().splitlines() if l and l.split('==')[0].lower() not in dev]; Path('/tmp/req-runtime.txt').write_text('\n'.join(lines)+'\n')" \
    && pip install --no-cache-dir --no-deps -r /tmp/req-runtime.txt \
    && pip install --no-cache-dir --no-deps ./backend \
    && rm -f /tmp/req-runtime.txt

COPY --from=web-builder /build/dist ./dist
COPY tools/fetch_model.py ./tools/fetch_model.py
COPY tools/fetch_clips.py ./tools/fetch_clips.py
COPY samples/ ./samples/
COPY evaluation/real_truth.json ./evaluation/real_truth.json
COPY evaluation/results/results.json ./evaluation/results/results.json
COPY evaluation/results/real-results.json ./evaluation/results/real-results.json
COPY docs/screenshots/failures/reference_non_empty_reject.jpg \
     docs/screenshots/failures/motion_global_sway.jpg \
     docs/screenshots/failures/yolox_dense_occlusion.jpg \
     docs/screenshots/failures/scale_and_surge_diagram.jpg \
     ./docs/screenshots/failures/

RUN mkdir -p /app/models /tmp/queue-analytics-demo \
    && python tools/fetch_model.py \
    && python -m queue_analytics.synthetic.generate /app/samples \
    && chown -R appuser:appuser /app /tmp/queue-analytics-demo

USER appuser
EXPOSE 8020

ENV QUEUE_ANALYTICS_MODE=demo \
    QUEUE_ANALYTICS_HOST=0.0.0.0 \
    QUEUE_ANALYTICS_PORT=8020 \
    QUEUE_ANALYTICS_STATIC_DIR=/app/dist \
    QUEUE_ANALYTICS_DATA_DIR=/tmp/queue-analytics-demo \
    QUEUE_ANALYTICS_SAMPLES_DIR=/app/samples \
    QUEUE_ANALYTICS_RESULTS_PATH=/app/evaluation/results/results.json \
    QUEUE_ANALYTICS_REAL_TRUTH_PATH=/app/evaluation/real_truth.json \
    QUEUE_ANALYTICS_FAILURES_DIR=/app/docs/screenshots/failures \
    QUEUE_ANALYTICS_MODEL_PATH=/app/models/object_detection_yolox_2022nov.onnx \
    QUEUE_ANALYTICS_DEMO_TTL_SECONDS=1800 \
    QUEUE_ANALYTICS_DEMO_MAX_CLIP_SECONDS=120 \
    QUEUE_ANALYTICS_DEMO_MAX_CPU_SECONDS=60

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8020/health/live', timeout=3)"

CMD ["python", "-m", "queue_analytics"]
