FROM docker.io/library/python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
WORKDIR /opt/prod/bmconhub
COPY deploy/catalog/requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt && python -m pip check
COPY bmconhub ./bmconhub
COPY pages/images/bmconhub-logo.png ./pages/images/bmconhub-logo.png
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65532:65532
ENTRYPOINT ["python", "-m", "bmconhub.server.catalog"]
