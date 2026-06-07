# Recruit Ops — live hub + API
FROM python:3.11-slim AS base
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY recruit_documenter ./recruit_documenter
COPY webhook_server.py ./
COPY hub ./hub
COPY sample_data ./sample_data
RUN pip install --no-cache-dir -e ".[mcp]"

EXPOSE 8090
ENV PORT=8090
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8090/health').status==200 else 1)"

# Live candidate-selection hub + REST API (auto-seeds a demo slate on first boot)
CMD ["recruit-ops-serve"]
