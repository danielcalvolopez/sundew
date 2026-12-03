#!/usr/bin/env bash
# Build the app image with the current commit baked in. Refuses a dirty tree: the sha would be a lie.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain -- src benchmark apps migrations docker)" ]; then
  echo "refusing to build: uncommitted changes in src benchmark apps migrations docker" >&2
  exit 1
fi
docker build -f docker/app.Dockerfile --build-arg GIT_SHA="$(git rev-parse HEAD)" -t "${1:-sundew-qa}" .
