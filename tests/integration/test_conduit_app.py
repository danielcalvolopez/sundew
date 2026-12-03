import subprocess
import uuid

import httpx
import pytest
from playwright.sync_api import sync_playwright

from tests.conftest import ROOT

BASE = "http://localhost:8080"
pytestmark = pytest.mark.docker


def register(email: str) -> httpx.Response:
    body = {"user": {"email": email, "password": "Pass-word-123", "username": email.split("@")[0]}}
    return httpx.post(f"{BASE}/api/users", json=body)


def test_home_serves_html():
    r = httpx.get(f"{BASE}/")
    assert r.status_code == 200
    assert "<div id=\"app\">" in r.text


def test_seed_user_can_log_in():
    r = httpx.post(f"{BASE}/api/users/login", json={"user": {"email": "demo@conduit-qa.io", "password": "Demo-pass-123"}})
    assert r.status_code == 200
    assert r.json()["user"]["token"]


def test_reset_restores_seed():
    email = f"x{uuid.uuid4().hex[:6]}@conduit-qa.io"
    assert register(email).status_code in (200, 201)
    subprocess.run([str(ROOT / "apps/conduit/reset.sh")], check=True, capture_output=True)
    assert register(email).status_code in (200, 201)


def test_no_external_requests():
    hosts = set()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("request", lambda req: hosts.add(httpx.URL(req.url).host))
        page.goto(f"{BASE}/", wait_until="networkidle")
        browser.close()
    assert hosts == {"localhost"}
