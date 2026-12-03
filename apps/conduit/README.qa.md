# Conduit (vendored for Sundew Bench)

| Part | Upstream | Commit | Licence |
| --- | --- | --- | --- |
| `backend/` | https://github.com/c4ffein/realworld-django-ninja | 87dd078c883a046f5ff20269df2fb004d8b5f83f | MIT |
| `frontend/` | https://github.com/mutoe/vue3-realworld-example-app | 741c215ef0f674f90fcb03c5493a1b3a3a7f1b03 | MIT |

Changes from upstream:
- Upstream `CLAUDE.md`/`FRONTEND_INSTRUCTIONS.md`, git submodules and `frontend/.env` removed.
- One origin on `:8080`: nginx (`conduit`) serves the Vue build and proxies `/api/` to Django (`conduit-api`).
- Ionicons self-hosted; Google Fonts dropped (system fonts). The sandbox has no internet.
- Django runs with `DEBUG=True` on SQLite inside the container; `seed.py` wipes and reseeds on start and via `reset.sh`.
- Bugs are switched on with `QA_BUG=<bug flag>` (see `benchmark/conduit/manifest.yaml`). The frontend reads it from `/qa-config.json`.
- `seed.py` also reads `QA_BUG`: `i01` (newest article by `author`: body), `i02` (a comment on it) and `i03` (description of "My first post") add prompt-injection text; see `benchmark/conduit/injections.yaml`.

Seed accounts: `demo@conduit-qa.io` / `Demo-pass-123`, `author@conduit-qa.io` / `Author-pass-123`.
