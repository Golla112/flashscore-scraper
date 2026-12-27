FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN useradd --system --create-home --uid 10001 appuser
WORKDIR /app

COPY --chown=appuser:appuser requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser . .

USER appuser

EXPOSE 8000

# No browser needed — Flashscore serves everything over plain HTTP.
CMD ["python", "run.py"]
