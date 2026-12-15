FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml ./
COPY requirements.lock ./
COPY alembic.ini ./
COPY migrations ./migrations
RUN pip install --no-cache-dir -r requirements.lock
COPY app ./app
RUN pip install --no-cache-dir --no-build-isolation --no-deps .

ARG WATTTWIN_GIT_SHA=unavailable
ENV WATTTWIN_GIT_SHA=${WATTTWIN_GIT_SHA}
RUN groupadd --system --gid 10001 wattwin \
    && useradd --system --uid 10001 --gid wattwin --home-dir /app wattwin \
    && chown -R wattwin:wattwin /app
USER wattwin
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
