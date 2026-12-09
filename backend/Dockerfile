FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Built from the project root (see docker-compose.yml). The API looks for the
# models in ml/ next to backend/, so the image keeps the same layout.
WORKDIR /app/backend

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ml /app/ml
COPY backend/alembic.ini .
COPY backend/migrations ./migrations
COPY backend/app ./app

EXPOSE 8000

# Only the frontend's nginx can reach this port (compose publishes no backend
# port), so its X-Forwarded-For header is trusted for the client address.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
