import re

import httpx
import pytest
from playwright.sync_api import sync_playwright

from qa.bench.appctl import start_variant
from qa.config import load_manifest

pytestmark = pytest.mark.docker
BASE = load_manifest("dashboard").host_url
PAGES = ["/admin/", "/admin/user/", "/admin/post/", "/admin/tag/", "/admin/tree/"]


def rows(base: str, path: str = "/admin/user/") -> list[str]:
    html = httpx.get(f"{base}{path}").text
    return re.findall(r"<tr>.*?</tr>", html, re.DOTALL)


def test_dashboard_starts_and_seed_is_deterministic():
    first = rows(start_variant("dashboard", None))
    first_posts = rows(BASE, "/admin/post/")
    second = rows(start_variant("dashboard", None))
    assert first == second
    assert len(first) == 6  # header row plus page size 5
    assert first_posts == rows(BASE, "/admin/post/")


def test_edits_are_reset_by_recreating_the_container():
    start_variant("dashboard", None)
    httpx.post(f"{BASE}/admin/tag/new/", data={"name": "Teal"})
    assert "Teal" in httpx.get(f"{BASE}/admin/tag/").text
    start_variant("dashboard", None)
    assert "Teal" not in httpx.get(f"{BASE}/admin/tag/").text


def test_no_external_requests_and_all_assets_load():
    start_variant("dashboard", None)
    hosts = set()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("request", lambda req: hosts.add(httpx.URL(req.url).host))
        for path in PAGES + ["/admin/user/new/", "/admin/user/?flt0_0=x"]:
            page.goto(f"{BASE}{path}", wait_until="networkidle")
        browser.close()
    assert hosts == {"localhost"}
    html = httpx.get(f"{BASE}/admin/").text
    assets = re.findall(r'(?:href|src)="(/admin/static/[^"?]+)', html)
    assert len(assets) >= 8
    for path in assets:
        r = httpx.get(f"{BASE}{path}")
        assert r.status_code == 200, path
        assert r.headers["content-type"].split(";")[0] in ("text/css", "text/javascript", "application/javascript"), path


def test_mobile_nav_reaches_tags_after_tapping_toggle():
    start_variant("dashboard", None)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 375, "height": 667})
        page.goto(f"{BASE}/admin/")
        assert not page.get_by_role("link", name="Tag").is_visible()
        page.get_by_role("button", name="Toggle navigation").click()
        page.get_by_role("link", name="Tag").click()
        page.wait_for_url("**/admin/tag/")
        browser.close()


def test_no_way_off_the_app_surface():
    start_variant("dashboard", None)
    for path in PAGES:
        hrefs = re.findall(r'href="([^"#]+)"', httpx.get(f"{BASE}{path}").text)
        offsite = [h for h in hrefs if h.startswith("http") or h == "/" or "example.com" in h]
        assert not offsite, (path, offsite)
    assert httpx.get(f"{BASE}/", follow_redirects=False).status_code == 302
    assert httpx.get(f"{BASE}/admin/post/export/csv/").status_code != 200


def test_row_delete_works_without_a_dialog_handler():
    start_variant("dashboard", None)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(f"{BASE}/admin/post/?search=Harry")
        assert page.locator("tbody tr").count() == 1
        page.locator("tbody tr").first.get_by_title("Delete Record").click()
        page.get_by_text("Record was successfully deleted").wait_for(timeout=5000)
        browser.close()
    assert "Harry" not in httpx.get(f"{BASE}/admin/post/").text


def test_seed_facts_the_flows_rely_on():
    start_variant("dashboard", None)
    assert "Teal" not in httpx.get(f"{BASE}/admin/tag/").text
    assert len(rows(BASE, "/admin/user/?search=Clarke")) == 4  # header plus three users
    assert len(rows(BASE, "/admin/post/?search=Harry")) == 2  # header plus one post
    assert len(rows(BASE, "/admin/user/?flt0_7=Taylor")) == 2  # header plus one user
