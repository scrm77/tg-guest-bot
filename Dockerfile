FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/app

RUN useradd --create-home --home-dir /home/app --shell /bin/bash app

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY bot.py register_webhook.py ./

RUN chown -R app:app /app /home/app
USER app

EXPOSE 8080
CMD ["python", "bot.py"]
