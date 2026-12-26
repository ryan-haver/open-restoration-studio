ARG PYTHON_IMAGE=python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /studio/app
COPY requirements.lock ./
RUN python -m pip install --disable-pip-version-check --no-cache-dir --require-hashes --only-binary=:all: -r requirements.lock \
    && python -m pip check \
    && mkdir -p /studio/work /studio/library /studio/outputs \
    && chown 10001:10001 /studio/work
ARG STUDIO_BUILD=local
ARG PYTHON_IMAGE
ENV STUDIO_BUILD=${STUDIO_BUILD}
LABEL org.opencontainers.image.revision="${STUDIO_BUILD}" \
      org.opencontainers.image.base.name="${PYTHON_IMAGE}"
COPY studio.py review_audio.py studio_access.py ./
COPY web/ ./web/
USER 10001:10001
EXPOSE 8776
HEALTHCHECK --interval=30s --timeout=5s --start-period=5m --start-interval=5s --retries=3 CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8776/readyz', timeout=3).close()"]
ENTRYPOINT ["python","-B","studio.py","--bind","0.0.0.0","--outputs","/studio/outputs"]
