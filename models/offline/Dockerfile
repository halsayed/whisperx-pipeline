# Model downloader for a connected machine without Kubernetes.
# See README.md in this folder.
FROM python:3.12-slim

RUN pip install --no-cache-dir "huggingface_hub==0.36.2"

COPY download_models.py /app/download_models.py

# HOME is set so the container works with any --user.
ENV MODELS_DIR=/models \
    HOME=/tmp \
    HF_HUB_DISABLE_TELEMETRY=1 \
    PYTHONUNBUFFERED=1

VOLUME /models
ENTRYPOINT ["python", "/app/download_models.py"]
