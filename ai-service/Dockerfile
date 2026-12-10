FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        poppler-utils \
        tesseract-ocr \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY extract.py service.py classifier.py field_extractor.py ./
COPY knowledge_chunks.py knowledge_embeddings.py index_knowledge.py knowledge_retrieval.py ./
COPY prompts/ ./prompts/
COPY knowledge-base/ ./knowledge-base/
COPY verifier.py transcript_completeness.py institution_check.py grade_check.py language_check.py ./
COPY verification_report.py report_pipeline.py ./
COPY revocation_check.py ./
ENV XDG_CACHE_HOME=/tmp
USER nobody

EXPOSE 8081
CMD ["python", "-m", "uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8081"]