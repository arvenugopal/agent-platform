FROM python:3.12-slim
WORKDIR /app
RUN addgroup --system agent && adduser --system --ingroup agent agent
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core ./core
COPY networks ./networks
COPY tools ./tools
COPY mcp ./mcp
COPY gateway ./gateway
COPY safety ./safety
COPY evals ./evals
COPY api ./api
COPY ui ./ui
USER agent
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
