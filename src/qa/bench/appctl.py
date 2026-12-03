import os
import subprocess
import time

import httpx

from qa.config import ROOT, load_manifest

READY_TIMEOUT_S = 90


def _compose(app: str, *args: str, bug_id: str | None = None) -> None:
    env = os.environ | {"QA_BUG": bug_id or ""}
    subprocess.run(["docker", "compose", *args], cwd=ROOT / "apps" / app, env=env, check=True, capture_output=True)


def _exited(app: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "ps", "-a", "--status", "exited", "--format", "{{.Name}}"],
        cwd=ROOT / "apps" / app, check=True, capture_output=True, text=True,
    )
    return out.stdout.strip()


def _wait_ready(app: str, url: str, ready_paths: list[str]) -> None:
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if dead := _exited(app):
            raise RuntimeError(f"{app} container exited: {dead}")
        try:
            if all(httpx.get(f"{url}{path}").status_code == 200 for path in ready_paths):
                return
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"{url} not ready after {READY_TIMEOUT_S}s")


def start_variant(app: str, bug_id: str | None) -> str:
    """Recreate the app's containers with QA_BUG set (or unset). Recreating the containers reseeds the app's data."""
    manifest = load_manifest(app)
    _compose(app, "up", "-d", "--build", "--force-recreate", bug_id=bug_id)
    _wait_ready(app, manifest.host_url, manifest.ready_paths)
    return manifest.host_url


def stop_variant(app: str) -> None:
    _compose(app, "down")
