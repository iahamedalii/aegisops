FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN pip install --no-cache-dir "pytest>=8.3.0,<9.0.0"

COPY sandbox_entry.py /opt/sandbox_entry.py
RUN chmod 555 /opt/sandbox_entry.py \
    && mkdir -p /workspace \
    && useradd --create-home --shell /bin/bash sandboxuser \
    && chown -R sandboxuser:sandboxuser /workspace

USER sandboxuser
WORKDIR /workspace

ENTRYPOINT ["python", "/opt/sandbox_entry.py"]
