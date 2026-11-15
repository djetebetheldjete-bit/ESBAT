#!/bin/sh
# Applique les migrations (opération idempotente), puis lance l'API.
set -e
mkdir -p "${STORAGE_DIR:-/app/data/files}" || {
  echo "TAXONOMIA : impossible de créer STORAGE_DIR (droits du disque monté ?)" >&2; exit 1; }
echo "TAXONOMIA : migrations de la base…"
alembic upgrade head
# Hébergement à un seul service : worker dans le même conteneur
if [ "${TAXONOMIA_EMBEDDED_WORKER:-false}" = "true" ]; then
  echo "TAXONOMIA : worker intégré démarré"
  python -m taxonomia.worker &
fi
exec "$@"
