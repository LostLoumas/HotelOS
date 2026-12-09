FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 UV_PROJECT_ENVIRONMENT=/venv PATH=/venv/bin:$PATH \
    DJANGO_SETTINGS_MODULE=config.settings.prod MEDIA_ROOT=/media
WORKDIR /app

RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .
RUN useradd --system app && mkdir -p /media && chown app /media
USER app

CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "4", "--threads", "4", \
     "--timeout", "60", "--access-logfile", "-"]
