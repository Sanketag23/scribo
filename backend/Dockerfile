# Scribo API — container image (works on Hugging Face Spaces, Render, Fly, etc.)
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

COPY --chown=user . .
RUN pip install --no-cache-dir --user -e . --no-deps

# Pre-download the FlashRank reranker model so the first query is fast
RUN python -c "from scribo.config import settings; from flashrank import Ranker; d=settings.COURSES_DATA_DIR/'flashrank_cache'; d.mkdir(parents=True, exist_ok=True); Ranker(cache_dir=str(d))"

ENV PORT=7860
EXPOSE 7860
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT}"]
