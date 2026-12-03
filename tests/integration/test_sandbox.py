"""Run inside the worker container: docker compose run --rm worker pytest -m docker tests/integration/test_sandbox.py"""

import json
import subprocess
import time
import uuid

import pytest
from playwright.sync_api import Error, sync_playwright

from qa.worker.sandbox import reap_sandboxes, start_sandbox, stop_sandbox

pytestmark = pytest.mark.docker
TARGET = "qa-test-target"


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check).stdout.strip()


@pytest.fixture(scope="module")
def target():
    docker("rm", "-f", TARGET, check=False)
    docker("run", "-d", "--name", TARGET, "nginx:alpine")
    docker("exec", TARGET, "sh", "-c", "echo '<title>Target</title><p>hello</p>' > /usr/share/nginx/html/index.html")
    yield TARGET
    docker("rm", "-f", TARGET, check=False)


@pytest.fixture
def sandbox(target):
    sb = start_sandbox(uuid.uuid4(), target)
    yield sb
    stop_sandbox(sb)


def test_sandbox_reaches_target(sandbox):
    with sync_playwright() as p:
        browser = p.chromium.connect(sandbox.ws_endpoint)
        page = browser.new_page()
        page.goto(f"http://{TARGET}/")
        assert page.title() == "Target"
        browser.close()


def test_sandbox_has_no_internet(sandbox):
    with sync_playwright() as p:
        browser = p.chromium.connect(sandbox.ws_endpoint)
        with pytest.raises(Error):
            browser.new_page().goto("https://example.com", timeout=5000)
        browser.close()


def test_sandbox_has_no_secrets(sandbox):
    env = json.loads(docker("inspect", "-f", "{{json .Config.Env}}", sandbox.container))
    assert not [e for e in env if e.startswith(("ANTHROPIC_API_KEY", "DATABASE_URL", "QA_API_KEY"))]


def test_stop_is_idempotent_and_cleans_network(target):
    sb = start_sandbox(uuid.uuid4(), target)
    stop_sandbox(sb)
    stop_sandbox(sb)
    assert docker("ps", "-aq", "--filter", f"name={sb.container}") == ""
    assert docker("network", "ls", "-q", "--filter", f"name={sb.network}") == ""
    assert TARGET in docker("ps", "--format", "{{.Names}}")  # the target itself is untouched


def test_reaper_removes_old_sandboxes():
    name, net = f"qa-sbx-old-{uuid.uuid4().hex[:6]}", f"qa-run-old-{uuid.uuid4().hex[:6]}"
    old = str(int(time.time()) - 3600)
    docker("network", "create", "--internal", "--label", "qa-sandbox=1", "--label", f"qa-created={old}", net)
    docker("run", "-d", "--name", name, "--network", net, "--label", "qa-sandbox=1", "--label", f"qa-created={old}",
           "nginx:alpine")
    assert reap_sandboxes(60) >= 1
    assert docker("ps", "-aq", "--filter", f"name={name}") == ""
    assert docker("network", "ls", "-q", "--filter", f"name={net}") == ""
