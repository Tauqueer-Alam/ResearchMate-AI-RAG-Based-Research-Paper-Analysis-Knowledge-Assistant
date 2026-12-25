FROM python:3.12-slim AS base
WORKDIR /workspace
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/workspace/data/huggingface OMP_NUM_THREADS=4
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt ./
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]

# Compose can run the full PyTorch models on a laptop.
FROM base AS local
# CPU wheels avoid installing GPU libraries on a laptop.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.6,<2.11" \
    && pip install --no-cache-dir -r requirements-ai.txt
COPY app app
COPY static static
COPY output/pdf output/pdf

# Render builds this final stage. No credentials are needed at build time.
FROM base AS hosted
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false \
    MALLOC_ARENA_MAX=2 EMBEDDINGS=onnx SEMANTIC_CHUNKING=true RERANK=true \
    GEMINI_MODEL=gemini-3.1-flash-lite
RUN pip install --no-cache-dir -r requirements-render.txt && pip check
COPY scripts/download_models.py scripts/
RUN python scripts/download_models.py
COPY app app
COPY output/pdf output/pdf
RUN python -m app.samples
COPY static static
RUN useradd --create-home researcher && mkdir -p data && chown researcher data
USER researcher
COPY scripts/check_image.py scripts/
RUN python -m scripts.check_image
