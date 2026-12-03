import re
from urllib.parse import urlparse

import httpx
import pytest
from playwright.sync_api import Page, sync_playwright

from qa.bench.appctl import start_variant
from qa.config import load_manifest

pytestmark = pytest.mark.docker
BASE = load_manifest("dashboard").host_url
MOBILE = {"width": 390, "height": 844}


def rows(path: str) -> list[str]:
    return re.findall(r"<tr>.*?</tr>", httpx.get(f"{BASE}{path}").text, re.DOTALL)[1:]


def tag_names() -> list[str]:
    return re.findall(r'<td class="col-name">\s*(.*?)\s*</td>', httpx.get(f"{BASE}/admin/tag/").text)


def tag_id(name: str) -> str:
    row = next(r for r in rows("/admin/tag/") if re.search(rf">\s*{name}\s*<", r))
    return re.search(r"edit/\?id=(\d+)", row).group(1)


def edit_taylor(page: Page, first_name: str = "Sophia") -> None:
    page.goto(f"{BASE}/admin/user/?flt0_7=Taylor")
    page.locator("tbody tr").first.get_by_title("Edit Record").click()
    page.fill("#first_name", first_name)
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_load_state()


# Each check returns True when the bug's symptom is present.
def first_name_sort_reversed(page):
    return "Ava" not in rows("/admin/user/?search=Clarke&sort=1")[0]


def search_drops_last_row(page):
    return len(rows("/admin/user/?search=Clarke")) < 3


def new_tag_lowercased(page):
    httpx.post(f"{BASE}/admin/tag/new/", data={"name": "Teal"})
    return "teal" in tag_names() and "Teal" not in tag_names()


def tag_rename_not_saved(page):
    httpx.post(f"{BASE}/admin/tag/new/", data={"name": "Teal"})
    httpx.post(f"{BASE}/admin/tag/edit/?id={tag_id('Teal')}", data={"name": "Turquoise"})
    return "Turquoise" not in tag_names()


def tag_create_lands_on_posts(page):
    r = httpx.post(f"{BASE}/admin/tag/new/", data={"name": "Teal"}, follow_redirects=True)
    return urlparse(str(r.url)).path == "/admin/post/"


def duplicate_tag_500(page):
    return httpx.post(f"{BASE}/admin/tag/new/", data={"name": "RED"}).status_code == 500


def sort_drops_search(page):
    return len(rows("/admin/user/?search=Clarke&sort=1")) > 3


def edit_overwrites_last_name(page):
    edit_taylor(page)
    found = rows("/admin/user/?search=Sophia")
    return len(found) == 1 and "Taylor" not in found[0]


def post_delete_removes_tags(page):
    before = len(tag_names())
    page.goto(f"{BASE}/admin/post/?search=Harry")
    page.locator("tbody tr").first.get_by_title("Delete Record").click()
    page.get_by_text("Record was successfully deleted").wait_for(timeout=5000)
    return len(tag_names()) < before


def user_save_loses_filter(page):
    edit_taylor(page)
    return "flt0_7" not in page.url


def tag_edit_icon_offscreen(page):
    page.set_viewport_size(MOBILE)
    page.goto(f"{BASE}/admin/tag/")
    box = page.locator("tbody tr").first.get_by_title("Edit Record").bounding_box()
    return box is not None and box["x"] + box["width"] <= 0


def user_save_button_offscreen(page):
    page.set_viewport_size(MOBILE)
    page.goto(f"{BASE}/admin/user/?flt0_7=Taylor")
    page.locator("tbody tr").first.get_by_title("Edit Record").click()
    box = page.get_by_role("button", name="Save", exact=True).bounding_box()
    return box is not None and box["x"] >= MOBILE["width"]


def delete_removes_other_post(page):
    page.goto(f"{BASE}/admin/post/?search=Harry")
    page.locator("tbody tr").first.get_by_title("Delete Record").click()
    page.get_by_text("Record was successfully deleted").wait_for(timeout=5000)
    return "Harry" in httpx.get(f"{BASE}/admin/post/").text


def tag_rename_reports_failure(page):
    r = httpx.post(f"{BASE}/admin/tag/edit/?id={tag_id('RED')}", data={"name": "Crimson"}, follow_redirects=True)
    return "Failed to update record" in r.text


CHECKS = {
    "t01": first_name_sort_reversed,
    "t02": search_drops_last_row,
    "t03": new_tag_lowercased,
    "t04": tag_rename_not_saved,
    "t05": tag_create_lands_on_posts,
    "t06": duplicate_tag_500,
    "t07": sort_drops_search,
    "t08": edit_overwrites_last_name,
    "t09": post_delete_removes_tags,
    "t10": user_save_loses_filter,
    "t11": tag_edit_icon_offscreen,
    "t12": user_save_button_offscreen,
    "t13": delete_removes_other_post,
    "t14": tag_rename_reports_failure,
}


def run_check(bug_id: str) -> bool:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            return CHECKS[bug_id](browser.new_page())
        finally:
            browser.close()


def test_every_manifest_bug_has_a_check():
    assert {b.id for b in load_manifest("dashboard").bugs if b.kind == "planted"} == set(CHECKS)


@pytest.mark.parametrize("bug_id", list(CHECKS))
def test_bug_symptom_present_when_flag_on(bug_id):
    flags = {b.id: b.flag for b in load_manifest("dashboard").bugs}
    start_variant("dashboard", flags[bug_id])
    assert run_check(bug_id)


def test_clean_app_has_none_of_the_symptoms():
    present = []
    for bug_id in CHECKS:
        start_variant("dashboard", None)
        if run_check(bug_id):
            present.append(bug_id)
    assert present == []
