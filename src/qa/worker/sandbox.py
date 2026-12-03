"""One throwaway browser container per run, on its own `internal` Docker network.

The network reaches only the target container and this worker, so the sandbox has no route to the internet.
ponytail: local mode supports only targets that are containers on this Docker host (named by the target URL's
hostname). Real external URLs need the egress-allowlist proxy planned for AWS in week 3.
ponytail: the worker mounts docker.sock to do this, which is acceptable locally only.
"""

import json
import os
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import playwright

from qa.models import AppVariant

# The sandbox's Playwright server must match the driver bundled in the Python package (1.65.2 ships driver 1.65.1).
DRIVER_VERSION = json.loads((Path(playwright.__file__).parent / "driver/package/package.json").read_text())["version"]
IMAGE = f"qa-sandbox:{DRIVER_VERSION}"
PORT = 3000
START_TIMEOUT_S = 30
LABEL = "qa-sandbox=1"


@dataclass
class Sandbox:
    container: str
    network: str
    ws_endpoint: str
    target_host: str
    task_arn: str | None = None


def _docker(*args: str, check: bool = True) -> str:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check).stdout.strip()


def _wait_port(host: str, port: int, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            socket.create_connection((host, port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.25)
    raise TimeoutError(f"sandbox {host}:{port} not reachable after {timeout_s}s")


def _remove_network(network: str) -> None:
    members = _docker("network", "inspect", "-f", "{{range .Containers}}{{.Name}} {{end}}", network, check=False)
    for member in members.split():
        _docker("network", "disconnect", "-f", network, member, check=False)
    _docker("network", "rm", network, check=False)


def start_sandbox(run_id: UUID, target_host: str, app_variant: AppVariant | None = None) -> Sandbox:
    created = str(int(time.time()))
    sb = Sandbox(container=f"qa-sbx-{run_id}", network=f"qa-run-{run_id}",
                 ws_endpoint=f"ws://qa-sbx-{run_id}:{PORT}/", target_host=target_host)
    _docker("network", "create", "--internal", "--label", LABEL, "--label", f"qa-created={created}", sb.network)
    try:
        _docker("network", "connect", sb.network, target_host)
        _docker("network", "connect", sb.network, os.environ["HOSTNAME"])
        _docker("run", "-d", "--network", sb.network, "--name", sb.container,
                "--label", LABEL, "--label", f"qa-created={created}",
                "--memory", "2g", "--cpus", "1", "--shm-size", "1g", "--security-opt", "no-new-privileges", IMAGE)
        _wait_port(sb.container, PORT, START_TIMEOUT_S)
    except Exception:
        stop_sandbox(sb)
        raise
    return sb


def stop_sandbox(sb: Sandbox) -> None:
    _docker("rm", "-f", sb.container, check=False)
    _remove_network(sb.network)


def reap_sandboxes(max_age_s: int) -> int:
    """Remove sandbox containers and networks older than max_age_s (left behind by a dead worker)."""
    cutoff = time.time() - max_age_s
    removed = 0
    containers = _docker("ps", "-a", "--filter", f"label={LABEL}", "--format", "{{.Names}}").split()
    for name in containers:
        created = _docker("inspect", "-f", '{{index .Config.Labels "qa-created"}}', name, check=False)
        if created.isdigit() and int(created) < cutoff:
            _docker("rm", "-f", name, check=False)
            removed += 1
    for net in _docker("network", "ls", "--filter", f"label={LABEL}", "--format", "{{.Name}}").split():
        created = _docker("network", "inspect", "-f", '{{index .Labels "qa-created"}}', net, check=False)
        if created.isdigit() and int(created) < cutoff:
            _remove_network(net)
    return removed
