# Build from the repository root:  docker build -f infrastructure/docker/api.Dockerfile -t worldos-api .
# The same image runs the API and the worker (different command).
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 worldos
WORKDIR /srv
COPY packages ./packages
COPY apps/api ./apps/api
RUN pip install --no-cache-dir \
      ./packages/contracts ./packages/spatial-engine ./packages/world-loader \
      ./packages/ai-engine ./packages/simulation-engine ./apps/api
RUN mkdir /data && chown worldos /data
USER worldos
EXPOSE 8000
CMD ["uvicorn", "worldos_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
