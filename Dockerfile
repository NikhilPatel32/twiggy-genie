FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    DEBUG=false \
    DATA_DIR=/app/data

WORKDIR /app/backend

# Install the existing tested dependency set.
COPY backend/requirements.txt backend/constraints-tested.txt ./

RUN python -m pip install --no-cache-dir \
    -r requirements.txt \
    -c constraints-tested.txt

# Copy application source and migration files.
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./alembic.ini

# Include the original competition dataset.
COPY data/twiggy_genie_v1 /app/data/twiggy_genie_v1

# Run the application as a non-root user.
RUN useradd --create-home --uid 10001 twiggy

USER twiggy

EXPOSE 10000

# Apply database migrations, seed the catalogue and start the server.
CMD ["sh", "-c", "set -eu; export TWIGGY_BASE_URL=http://127.0.0.1:${PORT:-10000}; python -m alembic upgrade head; python -m app.db.seed; exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]