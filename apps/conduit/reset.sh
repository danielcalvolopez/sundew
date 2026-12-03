#!/bin/sh
# Restore the deterministic seed in the running conduit-api container.
set -e
cd "$(dirname "$0")"
docker compose exec -T conduit-api python manage.py shell < seed.py
