FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt
RUN useradd --create-home --shell /usr/sbin/nologin forecastos
COPY --chown=forecastos:forecastos . .
# Docker copies this directory's ownership into a new named volume on first use,
# letting the non-root API and worker share private raw imports safely.
RUN mkdir -p /app/data/uploads && chown -R forecastos:forecastos /app/data
USER forecastos
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
