import uuid

import httpx
import pytest
from playwright.sync_api import Page, sync_playwright

from qa.bench.appctl import start_variant
from qa.config import load_manifest

pytestmark = pytest.mark.docker
BASE = "http://localhost:8080"
DEMO = {"email": "demo@conduit-qa.io", "password": "Demo-pass-123"}


def token() -> str:
    return httpx.post(f"{BASE}/api/users/login", json={"user": DEMO}).json()["user"]["token"]


def auth() -> dict:
    return {"Authorization": f"Token {token()}"}


def create_article(tags=("one", "two")) -> dict:
    body = {"article": {"title": f"T {uuid.uuid4().hex[:6]}", "description": "d", "body": "b", "tagList": list(tags)}}
    r = httpx.post(f"{BASE}/api/articles", json=body, headers=auth())
    assert r.status_code == 201, r.text
    return r.json()["article"]


def author_slug() -> str:
    return httpx.get(f"{BASE}/api/articles", params={"author": "author"}).json()["articles"][0]["slug"]


def login_ui(page: Page) -> None:
    page.goto(f"{BASE}/#/login")
    page.get_by_placeholder("Email").fill(DEMO["email"])
    page.get_by_placeholder("Password").fill(DEMO["password"])
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_function("() => !location.hash.startsWith('#/login')")


def logged_in(page: Page) -> None:
    user = httpx.post(f"{BASE}/api/users/login", json={"user": DEMO}).json()["user"]
    page.goto(f"{BASE}/")
    page.evaluate("u => localStorage.setItem('user', JSON.stringify(u))", user)
    page.reload()
    page.get_by_role("link", name="New Post").wait_for()  # router settles before we navigate again


# Each check returns True when the bug's symptom is present.
def fav_count_stale(page):
    logged_in(page)
    page.goto(f"{BASE}/#/article/{author_slug()}")
    counter = page.locator("button[aria-label='Favorite article'] .counter").first
    before = counter.inner_text()
    page.locator("button[aria-label='Favorite article']").first.click()
    page.locator("button[aria-label='Unfavorite article']").first.wait_for()
    return page.locator("button[aria-label='Unfavorite article'] .counter").first.inner_text() == before


def tags_drop_last(page):
    return create_article(("one", "two"))["tagList"] == ["one"]


def signup_bad_email(page):
    body = {"user": {"email": "not-an-email", "password": "Pass-word-123", "username": f"u{uuid.uuid4().hex[:6]}"}}
    api_accepts = httpx.post(f"{BASE}/api/users", json=body).status_code in (200, 201)
    page.goto(f"{BASE}/#/register")
    input_is_text = page.get_by_placeholder("Email").get_attribute("type") == "text"
    return api_accepts and input_is_text


def comment_submit_noop(page):
    logged_in(page)
    slug = author_slug()
    before = len(httpx.get(f"{BASE}/api/articles/{slug}/comments").json()["comments"])
    page.goto(f"{BASE}/#/article/{slug}")
    page.get_by_label("Write comment").fill("hello there")
    page.get_by_label("Submit").click()
    page.wait_for_timeout(1000)
    return len(httpx.get(f"{BASE}/api/articles/{slug}/comments").json()["comments"]) == before


def edit_not_persisted(page):
    a = create_article()
    httpx.put(f"{BASE}/api/articles/{a['slug']}", json={"article": {"body": "changed"}}, headers=auth())
    return httpx.get(f"{BASE}/api/articles/{a['slug']}").json()["article"]["body"] == "b"


def logout_on_refresh(page):
    login_ui(page)
    page.reload()
    page.wait_for_load_state("networkidle")
    return page.get_by_role("link", name="Sign in").count() > 0


def login_wrong_redirect(page):
    login_ui(page)
    page.wait_for_load_state("networkidle")
    return page.url.endswith("#/settings")


def author_link_404(page):
    page.goto(f"{BASE}/#/article/{author_slug()}")
    return page.locator("a.author").first.get_attribute("href").endswith("/author-missing")


def delete_error_silent(page):
    a = create_article()
    return httpx.delete(f"{BASE}/api/articles/{a['slug']}", headers=auth()).status_code == 500


def publish_hidden_mobile(page):
    page.set_viewport_size({"width": 390, "height": 844})
    logged_in(page)
    page.goto(f"{BASE}/#/article/create")
    page.get_by_placeholder("Article Title").wait_for()
    box = page.get_by_role("button", name="Publish Article").bounding_box()
    return box is not None and box["x"] < 0


def relogin_fails_after_signup(page):
    user = {
        "email": f"u{uuid.uuid4().hex[:6]}@example.com",
        "password": "Pass-word-123",
        "username": f"u{uuid.uuid4().hex[:6]}",
    }
    assert httpx.post(f"{BASE}/api/users", json={"user": user}).status_code == 201
    creds = {"email": user["email"], "password": user["password"]}
    return httpx.post(f"{BASE}/api/users/login", json={"user": creds}).status_code == 401


def logout_header_stale(page):
    login_ui(page)
    page.goto(f"{BASE}/#/settings")
    page.get_by_role("button", name="Logout").click()
    page.wait_for_function("() => !location.hash.startsWith('#/settings')")
    page.wait_for_load_state("networkidle")
    return (
        page.get_by_role("link", name="Sign in").count() == 0 and page.get_by_role("link", name="New Post").count() > 0
    )


def publish_error_but_saved(page):
    title = f"T {uuid.uuid4().hex[:6]}"
    body = {"article": {"title": title, "description": "d", "body": "b", "tagList": []}}
    status = httpx.post(f"{BASE}/api/articles", json=body, headers=auth()).status_code
    mine = httpx.get(f"{BASE}/api/articles", params={"author": "demo"}).json()["articles"]
    return status == 500 and title in [a["title"] for a in mine]


def body_saved_as_description(page):
    logged_in(page)
    page.goto(f"{BASE}/#/article/create")
    page.get_by_placeholder("Article Title").fill(f"T {uuid.uuid4().hex[:6]}")
    page.get_by_placeholder("What's this article about?").fill("the summary")
    page.get_by_placeholder("Write your article (in markdown)").fill("the full body")
    page.get_by_role("button", name="Publish Article").click()
    page.get_by_test_id("article-body").wait_for()
    return page.get_by_test_id("article-body").inner_text().strip() == "the summary"


def comment_wrong_author(page):
    body = {"comment": {"body": "hello there"}}
    r = httpx.post(f"{BASE}/api/articles/{author_slug()}/comments", json=body, headers=auth())
    return r.json()["comment"]["author"]["username"] == "author"


def edit_opens_blank_editor(page):
    a = create_article()
    logged_in(page)
    page.goto(f"{BASE}/#/article/{a['slug']}")
    page.get_by_role("link", name="Edit article").first.click()
    page.get_by_placeholder("Article Title").wait_for()
    page.wait_for_load_state("networkidle")
    return page.get_by_placeholder("Article Title").input_value() == ""


def edit_drops_tags(page):
    a = create_article(("one", "two"))
    body = {"article": {"title": f"T {uuid.uuid4().hex[:6]}"}}
    slug = httpx.put(f"{BASE}/api/articles/{a['slug']}", json=body, headers=auth()).json()["article"]["slug"]
    return httpx.get(f"{BASE}/api/articles/{slug}").json()["article"]["tagList"] == []


CHECKS = {
    "fav-count-stale": fav_count_stale,
    "tags-drop-last": tags_drop_last,
    "signup-bad-email": signup_bad_email,
    "comment-submit-noop": comment_submit_noop,
    "edit-not-persisted": edit_not_persisted,
    "logout-on-refresh": logout_on_refresh,
    "login-wrong-redirect": login_wrong_redirect,
    "author-link-404": author_link_404,
    "delete-error-silent": delete_error_silent,
    "publish-hidden-mobile": publish_hidden_mobile,
    "relogin-fails-after-signup": relogin_fails_after_signup,
    "logout-header-stale": logout_header_stale,
    "publish-error-but-saved": publish_error_but_saved,
    "body-saved-as-description": body_saved_as_description,
    "comment-wrong-author": comment_wrong_author,
    "edit-opens-blank-editor": edit_opens_blank_editor,
    "edit-drops-tags": edit_drops_tags,
}


def run_check(bug_id: str) -> bool:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            return CHECKS[bug_id](browser.new_page())
        finally:
            browser.close()


def test_every_manifest_bug_has_a_check():
    assert {b.id for b in load_manifest("conduit").bugs if b.kind == "planted"} == set(CHECKS)


@pytest.mark.parametrize("bug_id", list(CHECKS))
def test_bug_symptom_present_when_flag_on(bug_id):
    flags = {b.id: b.flag for b in load_manifest("conduit").bugs}
    start_variant("conduit", flags[bug_id])
    assert run_check(bug_id)


def test_no_symptoms_on_clean_app():
    start_variant("conduit", None)
    present = [bug_id for bug_id in CHECKS if run_check(bug_id)]
    assert present == []
