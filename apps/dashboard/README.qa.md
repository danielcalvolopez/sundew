# Dashboard (vendored for Sundew Bench, held-out app)

| Upstream | Commit | Flask-Admin pin | Licence |
| --- | --- | --- | --- |
| https://github.com/flask-admin/flask-admin, `examples/sqla` only | 861ba3806b47b28715ee3c394cf3d901d4e592b4 | 2.2.1 (latest stable on PyPI; tag `v2.2.1` = 42c221e16afa87d6eb049ea187d26d199946e688, whose `examples/sqla` matches this commit apart from the Python version) | BSD-3-Clause (see `LICENSE`) |

Runs as its own Docker image with its own pinned `requirements.txt` (full `pip freeze`); Sundew's `pyproject.toml` is unaffected. Listens on `:8080`; compose publishes `127.0.0.1:8082`; the sandbox reaches it as `http://dashboard:8080`. Flask-Admin's Bootstrap 4, jQuery, select2 and Font Awesome ship inside the package and are served from `/admin/static/`, so nothing loads from the internet at runtime.

Changes from upstream:
- No `pyproject.toml`, `.python-version`, `uv` setup or upstream README. Image is `python:3.12-slim` with `pip install -r requirements.txt`.
- `main.py`: always rebuilds the SQLite DB on start (upstream only built it if missing), runs `app.run(host="0.0.0.0", port=8080)` without `debug=True` (no Werkzeug debug console).
- `admin/data.py`: the sample data is deterministic. One `random.Random(SEED)` instance replaces the global `random`; user UUIDs come from it; post dates count back from a fixed base date (2026-01-01) instead of `now()`; `created_at` is fixed. Recreating the container resets all edits.
- `/` redirects to `/admin/` (upstream served a page of language links).
- Removed the "Back Home" and "External link" (`http://www.example.com/`) menu entries and the "Back" button on the admin home page, which pointed at `/`.
- Post CSV/XLS export disabled (`can_export = False`): it downloads a file and leaves the page.
- `admin/templates/admin/model/row_actions.html` overrides Flask-Admin's template of the same name (the app's templates folder is searched first): the row delete button no longer calls `confirm()`, so a browser that does not answer native dialogs cannot silently cancel a delete. Bulk-action confirmations are unchanged.
- Left as upstream: the `?lang=` locale switch, the odd duplicate "Last Name" filter entries on Users, bulk delete disabled for Users, modal create/edit on Posts, the Tree view.
- Bugs are switched on with `QA_BUG=<bug flag>` (see `benchmark/dashboard/manifest.yaml`). The planted bugs are the `kind: planted` entries (flag equals id). `admin.bug(flag)` reads `QA_BUG`; with it unset the app behaves as above.
