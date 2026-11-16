# API TAXONOMIA AI. Contexte de construction : racine du dépôt.
#   docker build -f apps/api/Dockerfile --build-arg GIT_COMMIT=$(git rev-parse --short=12 HEAD) .
FROM python:3.12-slim

ARG GIT_COMMIT=inconnu
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TAXONOMIA_GIT_COMMIT=${GIT_COMMIT} \
    STORAGE_DIR=/app/data/files

WORKDIR /app/apps/api
COPY apps/api/pyproject.toml ./
COPY apps/api/taxonomia ./taxonomia
RUN pip install --no-cache-dir .

COPY apps/api/alembic.ini ./
COPY apps/api/migrations ./migrations
COPY apps/api/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN useradd --system --uid 10001 taxonomia && mkdir -p /app/data/files \
    && chown -R taxonomia /app/data/files \
    && chmod +x /usr/local/bin/docker-entrypoint.sh
# Le conteneur démarre en root uniquement pour donner le disque monté (Render, volume Docker) à l'utilisateur
# taxonomia ; l'entrypoint abandonne aussitôt ces droits (setpriv) avant les migrations et l'API.

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "taxonomia.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
