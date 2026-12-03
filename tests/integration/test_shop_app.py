import re

import httpx
import pytest
from playwright.sync_api import sync_playwright

from qa.bench.appctl import start_variant
from qa.config import load_manifest

pytestmark = pytest.mark.docker
BASE = load_manifest("shop").host_url
DEMO = {"username": "johndoe", "password": "password"}


def listing(base: str) -> list[str]:
    names, page = [], 1
    while True:
        html = httpx.get(f"{base}/home", params={"page": page}).text
        names += re.findall(r"<h1[^>]*>([^<]+)</h1>", html)
        if "next</a>" not in html:
            return names
        page += 1


def test_shop_starts_and_seed_is_deterministic():
    first = listing(start_variant("shop", None))
    second = listing(start_variant("shop", None))
    assert first == second
    assert len(first) == 10


def test_search_filters_products_by_name():
    start_variant("shop", None)
    html = httpx.get(f"{BASE}/home", params={"q": "watch"}).text
    assert "Wrist Watch" in html and "Soap" not in html


def test_demo_user_pays_and_checks_out():
    start_variant("shop", None)
    with httpx.Client(base_url=BASE, follow_redirects=True) as c:
        assert "Invalid" not in c.post("/login", data=DEMO).text
        c.get("/shoppingCart/addProduct/5")
        assert "cardNumber" in c.get("/shoppingCart/checkout").text
        bad = c.post("/shoppingCart/checkout", data={"cardName": "J", "cardNumber": "abc", "expiry": "1", "cvv": "x"})
        assert "Payment accepted" not in bad.text
        ok = c.post("/shoppingCart/checkout", data={"cardName": "John Doe", "cardNumber": "4242 4242 4242 4242",
                                                    "expiry": "12/30", "cvv": "123"})
        assert "Payment accepted" in ok.text


def test_payment_rejects_a_past_expiry():
    start_variant("shop", None)
    card = {"cardName": "John Doe", "cardNumber": "4242 4242 4242 4242", "cvv": "123"}
    with httpx.Client(base_url=BASE, follow_redirects=True) as c:
        assert "Invalid" not in c.post("/login", data=DEMO).text
        c.get("/shoppingCart/addProduct/5")
        past = c.post("/shoppingCart/checkout", data={**card, "expiry": "01/20"})
        assert "Card has expired." in past.text
        assert "Payment accepted" not in past.text
        ok = c.post("/shoppingCart/checkout", data={**card, "expiry": "12/30"})
        assert "Payment accepted" in ok.text


def test_signing_out_empties_the_basket():
    start_variant("shop", None)
    with httpx.Client(base_url=BASE, follow_redirects=True) as c:
        assert "Invalid" not in c.post("/login", data=DEMO).text
        c.get("/shoppingCart/addProduct/5")
        assert "Bottle" in c.get("/shoppingCart").text
        c.get("/logout")
        assert "Invalid" not in c.post("/login", data=DEMO).text
        assert "Bottle" not in c.get("/shoppingCart").text


def test_no_external_requests():
    start_variant("shop", None)
    hosts = set()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("request", lambda req: hosts.add(httpx.URL(req.url).host))
        for path in ("/home", "/login", "/registration"):
            page.goto(f"{BASE}{path}", wait_until="networkidle")
        browser.close()
    assert hosts == {"localhost"}


def test_anonymous_login_page_assets_load():
    start_variant("shop", None)
    html = httpx.get(f"{BASE}/login").text
    assets = re.findall(r'(?:href|src)="(/(?:webjars|css|js)/[^"]+)"', html)
    assert len(assets) >= 3
    for path in assets:
        r = httpx.get(f"{BASE}{path}")
        assert r.status_code == 200, path
        assert r.headers["content-type"].split(";")[0] in ("text/css", "application/javascript"), path


def test_mobile_nav_reaches_login_after_tapping_toggle():
    start_variant("shop", None)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 375, "height": 667})
        page.goto(f"{BASE}/home")
        assert not page.get_by_role("link", name="Login").is_visible()
        page.get_by_role("button", name="Toggle navigation").click()
        page.get_by_role("link", name="Login").click()
        page.wait_for_url("**/login")
        browser.close()


def test_upstream_extras_are_gone():
    start_variant("shop", None)
    assert httpx.get(f"{BASE}/h2-console/").status_code in (302, 401, 403, 404)
    assert httpx.get(f"{BASE}/browser/index.html").status_code in (302, 401, 403, 404)
    with httpx.Client(base_url=BASE, follow_redirects=True) as c:
        assert "Invalid" in c.post("/login", data={"username": "admin", "password": "admin"}).text
        c.post("/login", data=DEMO)
        c.get("/shoppingCart/addProduct/5")
        assert "/product/" not in c.get("/shoppingCart").text
