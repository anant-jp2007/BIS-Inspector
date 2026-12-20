FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/model-cache/huggingface \
    FASTEMBED_CACHE_PATH=/model-cache/fastembed

# The existing tender renderer needs pdflatex and its template packages.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libgomp1 lmodern texlive-latex-recommended texlive-latex-extra \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# Use the CPU wheel so deployment does not require CUDA.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
 && pip install --no-cache-dir -r requirements.txt

RUN groupadd --gid 10001 bis \
 && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /app bis \
 && mkdir -p /model-cache /app/generated_tenders /app/uploaded_tenders \
 && chown -R bis:bis /app /model-cache
COPY --chown=bis:bis . .
USER bis

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
