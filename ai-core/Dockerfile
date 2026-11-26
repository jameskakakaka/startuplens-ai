FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/app/.hf

# CPU-only torch keeps the image ~1.5 GB smaller than the default CUDA build.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
COPY requirements.txt requirements-ci.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY startuplens_rag ./startuplens_rag
COPY data ./data

# Bake both models into the image so the container starts offline.
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('intfloat/multilingual-e5-small'); \
CrossEncoder('cross-encoder/mmarco-mMiniLMv2-L12-H384-v1')"

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "startuplens_rag.api:app", "--host", "0.0.0.0", "--port", "8000"]
