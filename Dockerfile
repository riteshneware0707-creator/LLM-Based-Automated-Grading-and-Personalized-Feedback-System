# Build the frontend, then serve everything from the FastAPI backend.
FROM node:20-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential default-jdk \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ ./backend/
COPY --from=frontend /build/frontend/dist ./frontend/dist
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser
ENV GRADING_LLM_PROVIDER=evidence \
    GRADING_REQUIRE_DOCKER=false \
    GRADING_ALLOW_SUBPROCESS_FALLBACK=true \
    GRADING_DB_PATH=/tmp/grading.db
EXPOSE 8000
CMD ["sh", "-c", "cd backend && uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
