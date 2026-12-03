import re

import pytest

from qa.agent.browser import new_session
from qa.agent.tools import execute_tool
from qa.models import Viewport


def ref(snapshot_text: str, role: str, name: str) -> str:
    m = re.search(rf'{role} "{re.escape(name)}"[^\n]*\[ref=((?:f\d+)?e\d+)\]', snapshot_text)
    assert m, snapshot_text
    return m.group(1)


@pytest.fixture
def session(browser, site_url):
    s = new_session(browser, site_url, Viewport.desktop)
    yield s
    s.page.context.close()


def test_snapshot_lists_interactive_refs(session, site_url):
    snap = session.open()
    assert snap.url == site_url
    assert snap.title == "Index"
    for role, name in [("link", "One"), ("link", "Two"), ("button", "Press me")]:
        ref(snap.text, role, name)


def test_snapshot_refs_target_elements(session, site_url):
    snap = session.open()
    result = session.click(ref(snap.text, "link", "One"))
    assert result == {"ok": True, "error": None, "url": site_url + "form.html"}


def test_click_and_type_by_ref(session, site_url):
    session.navigate(site_url + "form.html")
    snap = session.snapshot()
    assert session.type(ref(snap.text, "textbox", "Name"), "Ada")["ok"]
    assert session.select(ref(snap.text, "combobox", "Pick"), "b")["ok"]
    assert session.click(ref(snap.text, "button", "Echo"))["ok"]
    assert "Hello Ada" in session.snapshot().text


def test_unknown_ref_returns_error(session):
    session.open()
    result = session.click("e999")
    assert result["ok"] is False
    assert result["error"] == "unknown ref e999; use refs from the latest snapshot"


def test_navigate_off_domain_blocked(session, site_url):
    session.open()
    result = session.navigate("http://evil.example/")
    assert result == {"ok": False, "error": "blocked: outside target domain", "url": site_url}
    assert session.blocked_navigations == 1


def test_click_offsite_link_blocked(session, site_url):
    session.navigate(site_url + "offsite.html")
    session.click(ref(session.snapshot().text, "link", "Leave"))
    assert session.page.url == site_url + "offsite.html"
    assert session.blocked_navigations == 1


def test_form_post_offsite_blocked(session, site_url):
    session.navigate(site_url + "offsite.html")
    session.click(ref(session.snapshot().text, "button", "Send"))
    assert session.page.url == site_url + "offsite.html"
    assert session.blocked_navigations == 1


def test_js_redirect_blocked(session, site_url):
    session.navigate(site_url + "redirect.html")
    session.page.wait_for_timeout(300)
    assert session.blocked_navigations >= 1
    assert session.page.url.startswith(site_url)


def test_huge_page_truncated(session, site_url):
    session.navigate(site_url + "huge.html")
    text = session.snapshot().text
    assert len(text) < 20_000
    assert "…[truncated]" in text


def test_mobile_viewport_size(browser, site_url):
    s = new_session(browser, site_url, Viewport.mobile)
    assert s.page.viewport_size == {"width": 390, "height": 844}
    s.page.context.close()


def test_hash_changes_with_content(session, site_url):
    a = session.open()
    session.navigate(site_url + "form.html")
    b = session.snapshot()
    assert a.hash != b.hash
    assert len(a.hash) == 16


def test_screenshot_returns_png(session):
    session.open()
    assert session.screenshot().startswith(b"\x89PNG")


def test_same_page_reloaded_hashes_the_same(session, site_url):
    a = session.open()
    b = session.open()
    assert a.text != b.text  # refs differ between navigations
    assert a.hash == b.hash


def test_reload_loses_in_page_state(session, site_url):
    session.navigate(site_url + "form.html")
    session.type(ref(session.snapshot().text, "textbox", "Name"), "Ada")
    assert session.page.input_value("#name") == "Ada"
    assert session.reload() == {"ok": True, "error": None, "url": site_url + "form.html"}
    assert session.page.input_value("#name") == ""


def test_navigation_prefixed_ref_accepted(session, site_url):
    session.open()
    snap = session.open()
    link = ref(snap.text, "link", "One")
    assert link.startswith("f")
    assert session.click(link)["ok"]


def test_snapshot_waits_for_client_side_render_after_click(session, site_url):
    session.navigate(site_url + "delayed.html")
    session.click(ref(session.snapshot().text, "button", "Load"))
    assert "Rendered later" in session.snapshot().text


def test_snapshot_waits_for_render_after_hash_navigation(session, site_url):
    session.navigate(site_url + "delayed.html")
    session.navigate(site_url + "delayed.html#/settings")
    assert "Route #/settings" in session.snapshot().text


def off_domain_hits(hosts):
    return [h for h in hosts if h.startswith("localhost")]


def test_server_redirect_off_domain_blocked(session, site_url, hosts):
    session.navigate(site_url + "form.html")
    result = session.navigate(site_url + "bounce-off")
    assert result["ok"] is False or session.page.url.startswith(site_url)
    assert session.page.url.startswith(site_url)
    assert session.blocked_navigations == 1
    assert off_domain_hits(hosts) == []


def test_redirect_chain_blocked_at_the_off_domain_hop(session, site_url, hosts):
    session.navigate(site_url + "bounce-twice")
    assert session.blocked_navigations == 1
    assert off_domain_hits(hosts) == []


def test_on_domain_redirect_followed(session, site_url):
    session.navigate(site_url + "bounce-local")
    assert "TITLE: Form" in session.snapshot().text
    assert session.blocked_navigations == 0


@pytest.mark.parametrize("path, target", [("bounce-local", "form.html"), ("bounce-frag", "form.html#top")])
def test_on_domain_redirect_lands_on_the_target_url(session, site_url, requests_seen, path, target):
    result = session.navigate(site_url + path)
    snap = session.snapshot()
    assert result["url"] == session.page.url == snap.url == site_url + target
    assert f"URL: {site_url}{target}\n" in snap.text
    assert "TITLE: Form" in snap.text
    assert requests_seen == [f"GET /{path}", "GET /form.html"]


def test_form_post_redirect_lands_on_the_target_and_posts_once(session, site_url, requests_seen):
    session.navigate(site_url + "post.html")
    requests_seen.clear()
    result = session.click(ref(session.snapshot().text, "button", "Submit"))
    assert result == {"ok": True, "error": None, "url": site_url + "form.html"}
    assert "TITLE: Form" in session.snapshot().text
    assert requests_seen == ["POST /bounce-post", "GET /form.html"]


@pytest.mark.parametrize("path", ["bounce-204", "bounce-download"])
def test_redirect_to_a_204_or_a_download_keeps_the_current_page(session, site_url, path):
    session.navigate(site_url + "form.html")
    session.navigate(site_url + path)
    snap = session.snapshot()
    assert session.page.url == snap.url == site_url + "form.html"
    assert "TITLE: Form" in snap.text
    assert session.blocked_navigations == 0


def test_post_redirect_to_its_own_url_is_not_replayed_by_reload(session, site_url, requests_seen):
    session.navigate(site_url + "post.html")
    requests_seen.clear()
    assert session.click(ref(session.snapshot().text, "button", "Save"))["url"] == site_url + "post.html"
    assert session.reload()["ok"]
    assert "TITLE: Post" in session.snapshot().text
    assert requests_seen == ["POST /post.html", "GET /post.html", "GET /post.html"]


def test_post_redirect_to_its_own_url_with_a_fragment_renders_the_page(session, site_url, requests_seen):
    session.navigate(site_url + "post.html")
    requests_seen.clear()
    result = session.click(ref(session.snapshot().text, "button", "Comment"))
    assert result["url"] == session.page.url == site_url + "post.html?c=1"
    assert "TITLE: Post" in session.snapshot().text
    assert requests_seen == ["POST /post.html?c=1", "GET /post.html?c=1"]


def test_redirect_hop_sends_the_cookie_the_previous_hop_set(session, site_url):
    session.page.context.add_cookies([{"name": "sid", "value": "old", "url": site_url}])
    session.navigate(site_url + "bounce-cookie")
    assert "cookie: sid=new" in session.snapshot().text


def test_target_blank_popup_blocked(session, site_url, hosts):
    session.navigate(site_url + "popup.html")
    session.click(ref(session.snapshot().text, "link", "Open tab"))
    session.page.wait_for_timeout(300)
    assert session.blocked_navigations == 1
    assert session.page.context.pages == [session.page]
    assert off_domain_hits(hosts) == []


def test_window_open_blocked(session, site_url, hosts):
    session.navigate(site_url + "popup.html")
    session.click(ref(session.snapshot().text, "button", "Open window"))
    session.page.wait_for_timeout(300)
    assert session.blocked_navigations == 1
    assert session.page.context.pages == [session.page]
    assert off_domain_hits(hosts) == []


def test_off_domain_websocket_blocked(session, site_url):
    session.navigate(site_url + "popup.html")
    session.click(ref(session.snapshot().text, "button", "Open socket"))
    assert session.blocked_navigations == 1
    assert "ws closed" in session.snapshot().text


def test_confirm_is_accepted_and_reported(session, site_url):
    session.navigate(site_url + "dialog.html")
    assert session.click(ref(session.snapshot().text, "button", "Delete"))["ok"]
    text = session.snapshot().text
    assert "Deleted" in text
    assert text.startswith('Dialog (confirm) accepted: "Delete this item?"\n')
    assert "Dialog (" not in session.snapshot().text


def test_prompt_is_dismissed(session, site_url):
    session.navigate(site_url + "dialog.html")
    assert session.click(ref(session.snapshot().text, "button", "Name"))["ok"]
    text = session.snapshot().text
    assert "No name" in text
    assert 'Dialog (prompt) dismissed: "Your name?"' in text


def test_dialog_text_stays_inside_the_wrapper(session, site_url):
    session.navigate(site_url + "dialog.html")
    button = ref(session.snapshot().text, "button", "Delete")
    blocks, _ = execute_tool("click", {"ref": button}, session)
    text = blocks[1]["text"]
    line = 'Dialog (confirm) accepted: "Delete this item?"'
    assert text.count(line) == 1
    assert text.index('<page_snapshot untrusted="true">') < text.index(line) < text.index("</page_snapshot>")
    assert line not in blocks[0]["text"]


def test_backslash_url_never_reaches_the_other_host(session, site_url, hosts):
    host = site_url.split("//")[1].rstrip("/")
    session.navigate(f"http://evil.example\\@{host}/")
    assert session.blocked_navigations == 1
    assert not [h for h in hosts if h.startswith("evil.example")]


@pytest.fixture
def logged(browser, site_url):
    s = new_session(browser, site_url, Viewport.desktop, network_log=True)
    yield s
    s.page.context.close()


def test_failed_requests_and_console_errors_are_reported_once(logged, site_url):
    logged.navigate(site_url + "network.html")
    assert logged.click(ref(logged.snapshot().text, "button", "Load"))["ok"]
    snap = logged.snapshot()
    assert "Done" in snap.text
    assert snap.text.startswith(f"Request failed: GET {site_url}missing -> 404\nConsole error: \"kaboom\"\nURL: ")
    again = logged.snapshot()
    assert "Request failed" not in again.text and "Console error" not in again.text
    assert again.hash == snap.hash


def test_network_events_are_capped(logged, site_url):
    logged.navigate(site_url + "network.html")
    logged.page.evaluate("Promise.all(Array.from({length: 25}, () => fetch('/missing')))")
    lines = logged.snapshot().text.splitlines()
    assert sum(line.startswith("Request failed") for line in lines) == 20
    assert "…5 more events" in lines


def test_network_log_is_off_by_default(session, site_url):
    session.navigate(site_url + "network.html")
    session.click(ref(session.snapshot().text, "button", "Load"))
    text = session.snapshot().text
    assert "Done" in text
    assert "Request failed" not in text and "Console error" not in text
