FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Pre-install common Python backend & testing libraries for offline pytest verification
RUN pip install --no-cache-dir \
    "pytest>=8.3.0,<9.0.0" \
    "pytest-asyncio>=0.24.0,<1.0.0" \
    "pydantic>=2.9.0,<3.0.0" \
    "fastapi>=0.115.0,<1.0.0" \
    "flask>=3.0.0,<4.0.0" \
    "httpx>=0.28.0,<1.0.0" \
    "sqlalchemy>=2.0.0,<3.0.0" \
    "psycopg[binary]>=3.2.0,<4.0.0" \
    "redis>=5.2.0,<6.0.0" \
    "fakeredis>=2.26.0,<3.0.0"

COPY sandbox_entry.py /opt/sandbox_entry.py
RUN chmod 555 /opt/sandbox_entry.py \
    && mkdir -p /workspace \
    && useradd --create-home --shell /bin/bash sandboxuser \
    && chown -R sandboxuser:sandboxuser /workspace

USER sandboxuser
WORKDIR /workspace

ENTRYPOINT ["python", "/opt/sandbox_entry.py"]
