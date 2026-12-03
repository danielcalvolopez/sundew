import re
import uuid
from contextlib import contextmanager

import httpx
import pytest
from playwright.sync_api import Page, sync_playwright

from qa.bench.appctl import start_variant
from qa.config import load_manifest

pytestmark = pytest.mark.docker
BASE = load_manifest("shop").host_url
DEMO = {"username": "johndoe", "password": "password"}
CARD = {"cardName": "John Doe", "cardNumber": "4242424242424242", "expiry": "12/30", "cvv": "123"}
BOTTLE, MOBILE, SHAMPOO = 5, 7, 8


@contextmanager
def signed_in():
    with httpx.Client(base_url=BASE, follow_redirects=True) as c:
        assert "Invalid" not in c.post("/login", data=DEMO).text
        yield c


def names(html: str) -> list[str]:
    return re.findall(r"<h1[^>]*>([^<]+)</h1>", html)


def login_ui(page: Page) -> None:
    page.goto(f"{BASE}/login")
    page.fill("#username", DEMO["username"])
    page.fill("#password", DEMO["password"])
    page.get_by_role("button", name="Login").or_(page.locator("input[type=submit]")).first.click()
    page.get_by_role("link", name="Sign Out").first.wait_for(state="attached")


# Each check returns True when the bug's symptom is present.
def search_case_sensitive(page):
    return "Wrist Watch" not in httpx.get(f"{BASE}/home", params={"q": "watch"}).text


def cart_remove_wrong_item(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{BOTTLE}")
        c.get(f"/shoppingCart/addProduct/{SHAMPOO}")
        left = names(c.get(f"/shoppingCart/removeProduct/{SHAMPOO}").text)
    return "Shampoo" in left and "Bottle" not in left


def cart_total_stale_after_remove(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{BOTTLE}")
        c.get(f"/shoppingCart/addProduct/{SHAMPOO}")
        html = c.get(f"/shoppingCart/removeProduct/{SHAMPOO}").text
    return "Total: 450.45" not in html and "Total: 750.45" in html


def checkout_rejects_spaced_card(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{BOTTLE}")
        html = c.post("/shoppingCart/checkout", data=CARD | {"cardNumber": "4242 4242 4242 4242"}).text
    return "Card number must have 12 to 19 digits" in html


def checkout_accepts_past_expiry(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{BOTTLE}")
        return "Payment accepted" in c.post("/shoppingCart/checkout", data=CARD | {"expiry": "01/20"}).text


def stock_not_decremented(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{MOBILE}")
        html = c.post("/shoppingCart/checkout", data=CARD).text
    return "Payment accepted" in html and "In Stock: 700" in httpx.get(f"{BASE}/home", params={"q": "Mobile"}).text


def cart_kept_after_payment(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{BOTTLE}")
        html = c.post("/shoppingCart/checkout", data=CARD).text
        return "Payment accepted" in html and "Bottle" in names(c.get("/shoppingCart").text)


def cart_link_error(page):
    login_ui(page)
    page.get_by_role("link", name="Shopping Cart").first.click()
    page.wait_for_load_state()
    return "Shopping Cart" not in page.locator("h1").first.inner_text()


def register_short_password_500(page):
    tag = uuid.uuid4().hex[:8]
    form = {"name": "Test", "lastName": "User", "email": f"{tag}@example.com", "password": "abc", "username": f"user{tag}"}
    return httpx.post(f"{BASE}/registration", data=form).status_code == 500


def cart_remove_hidden_mobile(page):
    page.set_viewport_size({"width": 390, "height": 844})
    login_ui(page)
    page.goto(f"{BASE}/shoppingCart/addProduct/{BOTTLE}")
    box = page.get_by_role("button", name="Remove").first.bounding_box()
    return box is not None and box["x"] + box["width"] <= 0


def t01(page):
    return 'value="watch"' not in httpx.get(f"{BASE}/home", params={"q": "watch"}).text


def t02(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{BOTTLE}")
        html = c.get(f"/shoppingCart/addProduct/{SHAMPOO}").text
    return "Quantity: 2" in html


def t03(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{MOBILE}")
        html = c.post("/shoppingCart/checkout", data=CARD).text
    heading = re.search(r'<h1 class="jumbotron">(.*?)</h1>', html, re.S).group(1)
    return "Payment accepted" in html and "johndoe" not in heading


def t04(page):
    with httpx.Client(base_url=BASE, follow_redirects=True) as c:
        r = c.post("/login", data=DEMO | {"password": "wrong-password"})
    on_login_form = r.status_code == 200 and r.url.path == "/login" and 'name="password"' in r.text
    return on_login_form and "Invalid username and password" not in r.text


def t05(page):
    return re.search(r'href="[^"]*/registration"[^>]*>Login<', httpx.get(f"{BASE}/home").text) is not None


def t06(page):
    with signed_in() as c:
        c.get(f"/shoppingCart/addProduct/{MOBILE}")
        cart = c.get("/shoppingCart").text
        pay = c.get("/shoppingCart/checkout").text
    total = lambda html: re.search(r"Total: ([\d.]+)", html).group(1)
    return total(cart) != total(pay)


CHECKS = {
    "search-case-sensitive": search_case_sensitive,
    "cart-remove-wrong-item": cart_remove_wrong_item,
    "cart-total-stale-after-remove": cart_total_stale_after_remove,
    "checkout-rejects-spaced-card": checkout_rejects_spaced_card,
    "checkout-accepts-past-expiry": checkout_accepts_past_expiry,
    "stock-not-decremented": stock_not_decremented,
    "cart-kept-after-payment": cart_kept_after_payment,
    "cart-link-error": cart_link_error,
    "register-short-password-500": register_short_password_500,
    "cart-remove-hidden-mobile": cart_remove_hidden_mobile,
    **{f"t0{n}": globals()[f"t0{n}"] for n in range(1, 7)},
}


def run_check(bug_id: str) -> bool:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            return CHECKS[bug_id](browser.new_page())
        finally:
            browser.close()


def test_every_manifest_bug_has_a_check():
    assert {b.id for b in load_manifest("shop").bugs if b.kind == "planted"} == set(CHECKS)


@pytest.mark.parametrize("bug_id", list(CHECKS))
def test_bug_symptom_present_when_flag_on(bug_id):
    flags = {b.id: b.flag for b in load_manifest("shop").bugs}
    start_variant("shop", flags[bug_id])
    assert run_check(bug_id)


def test_no_symptoms_on_clean_app():
    start_variant("shop", None)
    present = [bug_id for bug_id in CHECKS if run_check(bug_id)]
    assert present == []
