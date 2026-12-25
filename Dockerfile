FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock README.md ./
RUN uv export --format requirements-txt --no-hashes --no-dev | grep -v "^-e " > requirements.txt \
    && pip install --no-cache-dir -r requirements.txt

COPY app/ .
RUN chmod -R a+rX /app

RUN useradd --no-create-home appuser
USER appuser

ENV WEB_CONCURRENCY=2
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')"

# --no-access-log: sign-in details are in query strings; main.py logs method and path instead.
# --timeout-keep-alive: must outlast the shared ALB's 4000 s idle timeout, or the ALB reuses
# a connection we just closed and the student gets a 502.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", \
     "--proxy-headers", "--forwarded-allow-ips", "*", \
     "--no-access-log", "--timeout-keep-alive", "4100"]
