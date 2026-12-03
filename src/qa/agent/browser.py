import hashlib
import html
import json
import re
import time
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin

from playwright.sync_api import (
    APIResponse,
    Browser,
    ConsoleMessage,
    Dialog,
    Error,
    Page,
    Request,
    Response,
    Route,
    WebSocketRoute,
)

from qa.agent.domain import is_allowed
from qa.models import VIEWPORT_SIZES, Viewport

MAX_ARIA_CHARS = 12_000
SETTLE_MS = 5_000
ACTION_TIMEOUT_MS = 5_000
RENDER_TIMEOUT_S = 3.0
RENDER_QUIET_S = 0.5  # ponytail: fixed quiet window; tune if animated pages never settle
RENDER_POLL_MS = 100
MAX_REDIRECTS = 10
MAX_EVENTS = 20  # per snapshot; a page that errors in a loop would otherwise flood the context
MAX_EVENT_URL = 200
REF = re.compile(r"(f\d+)?e\d+")  # Playwright AI-snapshot refs: e3, then f1e3 after each navigation
REF_TOKEN = re.compile(r" \[ref=[^\]]+\]")


@dataclass(frozen=True)
class Snapshot:
    url: str
    title: str
    text: str
    hash: str


class BrowserSession:
    """One page on the target site. Guards the whole browser context: every request, redirect hop, popup and
    WebSocket outside the target's origin is blocked; off-domain attempts are counted in blocked_navigations."""

    def __init__(self, page: Page, target_url: str, network_log: bool = False):
        self.page = page
        self.target_url = target_url
        self.blocked_navigations = 0
        self._landing: tuple[str, APIResponse] | None = None
        self._events: list[str] = []
        page.on("dialog", self._handle_dialog)
        if network_log:
            page.on("response", self._log_response)
            page.on("console", self._log_console)
        context = page.context
        context.route("**/*", self._guard)
        context.route_web_socket(lambda url: True, self._guard_websocket)
        context.on("page", self._close_popup)

    def _block(self, route: Route, request: Request) -> None:
        if request.is_navigation_request():
            if self._is_main_or_popup(request):
                self.blocked_navigations += 1
            route.fulfill(status=204)  # 204 cancels the navigation and keeps the current page
        else:
            route.abort()

    def _is_main_or_popup(self, request: Request) -> bool:
        try:
            return request.frame == self.page.main_frame
        except Error:  # a popup's opening request is issued before its frame exists; blocking it stops the popup
            return True

    def _guard(self, route: Route, request: Request) -> None:
        if not is_allowed(request.url, self.target_url):
            self._block(route, request)
            return
        if request.is_navigation_request():
            landing, self._landing = self._landing, None
            if landing and landing[0] == request.url and request.method == "GET":
                route.fulfill(response=landing[1])
                return
        # Follow redirects ourselves so every hop is checked: the browser doesn't route redirect hops, not even
        # those of a fulfilled 3xx. A redirected navigation that ends in a document gets a refresh page, so the
        # browser lands on the final URL with a new, routed navigation, answered above with the fetched response.
        # ponytail: fetch/XHR redirects are still answered under the first URL (JS sees response.url unchanged),
        # and page.goto returns the refresh page; _settle waits for the landing. Revisit if an app needs either.
        url, method, body, headers = request.url, request.method, request.post_data_buffer, None
        for _ in range(MAX_REDIRECTS):
            response = route.fetch(url=url, method=method, headers=headers, post_data=body, max_redirects=0)
            location = response.headers.get("location")
            if not (300 <= response.status < 400 and location):
                if (url, method) != (request.url, request.method) and self._commits(request, response):
                    landed = urldefrag(url).url  # a request URL has no fragment
                    # A fragment on the same URL would be a same-document jump that never fetches the slot.
                    refresh_url = landed if landed == request.url else url
                    self._landing = (landed, response)
                    refresh = f'<meta http-equiv="refresh" content="0;url={html.escape(refresh_url)}">'
                    route.fulfill(content_type="text/html", body=refresh)
                    return
                route.fulfill(response=response)
                return
            url = urljoin(url, location)
            # The browser's Cookie header predates this hop's Set-Cookie; without one, fetch sends the context's jar.
            headers = {k: v for k, v in request.headers.items() if k.lower() != "cookie"}
            if response.status in (301, 302, 303):
                method, body = "GET", None
            if not is_allowed(url, self.target_url):
                self._block(route, request)
                return
        route.abort()

    @staticmethod
    def _commits(request: Request, response: APIResponse) -> bool:
        """Whether a navigation ending in this response replaces the document; a 204/205 or a download doesn't."""
        attachment = response.headers.get("content-disposition", "").lower().startswith("attachment")
        return request.is_navigation_request() and response.status not in (204, 205) and not attachment

    def _guard_websocket(self, ws: WebSocketRoute) -> None:
        http_url = re.sub(r"^ws", "http", ws.url)  # ws:// -> http://, wss:// -> https://
        if is_allowed(http_url, self.target_url):
            ws.connect_to_server()
            return
        self.blocked_navigations += 1
        ws.close()

    def _close_popup(self, page: Page) -> None:
        # Off-domain popups never get here (their opening request is blocked). On-domain ones are closed so the
        # agent keeps one tab. ponytail: a target=_blank link into the site then does nothing; reopen it in the
        # main tab if an app needs that.
        if page is not self.page:
            page.close()

    def _handle_dialog(self, dialog: Dialog) -> None:
        # The agent has no tool to type into a prompt, so it is dismissed.
        # ponytail: confirm is always accepted; add a dialog tool if a flow ever needs Cancel.
        accepted = dialog.type != "prompt"
        self._events.append(f"Dialog ({dialog.type}) {'accepted' if accepted else 'dismissed'}: {json.dumps(dialog.message)}")
        dialog.accept() if accepted else dialog.dismiss()

    def _log_response(self, response: Response) -> None:
        if response.status >= 400:
            url = response.url[:MAX_EVENT_URL]
            self._events.append(f"Request failed: {response.request.method} {url} -> {response.status}")

    def _log_console(self, message: ConsoleMessage) -> None:
        # Chromium echoes every failed response as a console error; _log_response already has those.
        if message.type == "error" and not message.text.startswith("Failed to load resource"):
            self._events.append(f"Console error: {json.dumps(message.text[:MAX_EVENT_URL])}")

    def _settle(self) -> None:
        """Wait for the network, then for client-side rendering: the page counts as settled once its
        accessibility tree stops changing (SPAs re-render after hash routes and clicks with no network)."""
        try:
            self.page.wait_for_load_state("networkidle", timeout=SETTLE_MS)
        except Error:
            pass
        previous, stable_since = None, None
        deadline = time.monotonic() + RENDER_TIMEOUT_S
        while time.monotonic() < deadline:
            current = self.page.locator("body").aria_snapshot(mode="ai")  # a default-mode snapshot drops the ai refs
            now = time.monotonic()
            if current != previous:
                previous, stable_since = current, now
            elif now - stable_since >= RENDER_QUIET_S:
                return
            self.page.wait_for_timeout(RENDER_POLL_MS)

    def _result(self, error: str | None = None) -> dict:
        return {"ok": error is None, "error": error, "url": self.page.url}

    def _act(self, ref: str, action) -> dict:
        locator = self.page.locator(f"aria-ref={ref}")
        if not REF.fullmatch(ref) or locator.count() == 0:
            return self._result(f"unknown ref {ref}; use refs from the latest snapshot")
        try:
            action(locator)
        except Error as e:
            return self._result(str(e).splitlines()[0])
        self._settle()
        return self._result()

    def open(self) -> Snapshot:
        self.page.goto(self.target_url)
        self._settle()
        return self.snapshot()

    def snapshot(self) -> Snapshot:
        aria = self.page.locator("body").aria_snapshot(mode="ai")
        if len(aria) > MAX_ARIA_CHARS:
            aria = aria[:MAX_ARIA_CHARS] + "\n…[truncated]"
        text = f"URL: {self.page.url}\nTITLE: {self.page.title()}\n\n{aria}"
        # refs change on every navigation; hash the page without them so an unchanged page hashes the same.
        # Event lines stay out of the hash: a page that keeps raising the same one is still looping.
        digest = hashlib.sha256(REF_TOKEN.sub("", text).encode()).hexdigest()[:16]
        events, dropped = self._events[:MAX_EVENTS], len(self._events) - MAX_EVENTS
        if dropped > 0:
            events.append(f"…{dropped} more events")
        text = "".join(f"{line}\n" for line in events) + text
        self._events.clear()
        return Snapshot(self.page.url, self.page.title(), text, digest)

    def navigate(self, url: str) -> dict:
        if not is_allowed(url, self.target_url):
            self.blocked_navigations += 1
            return self._result("blocked: outside target domain")
        try:
            self.page.goto(url)
        except Error as e:
            return self._result(str(e).splitlines()[0])
        self._settle()
        return self._result()

    def reload(self) -> dict:
        try:
            self.page.reload()
        except Error as e:
            return self._result(str(e).splitlines()[0])
        self._settle()
        return self._result()

    def click(self, ref: str) -> dict:
        return self._act(ref, lambda loc: loc.click(timeout=ACTION_TIMEOUT_MS))

    def type(self, ref: str, text: str) -> dict:
        return self._act(ref, lambda loc: loc.fill(text, timeout=ACTION_TIMEOUT_MS))

    def select(self, ref: str, value: str) -> dict:
        return self._act(ref, lambda loc: loc.select_option(value, timeout=ACTION_TIMEOUT_MS))

    def press(self, key: str) -> dict:
        try:
            self.page.keyboard.press(key)
        except Error as e:
            return self._result(str(e).splitlines()[0])
        self._settle()
        return self._result()

    def screenshot(self) -> bytes:
        return self.page.screenshot()


def new_session(browser: Browser, target_url: str, viewport: Viewport, proxy: dict | None = None,
                network_log: bool = False) -> BrowserSession:
    width, height = VIEWPORT_SIZES[viewport]
    context = browser.new_context(viewport={"width": width, "height": height}, proxy=proxy)
    return BrowserSession(context.new_page(), target_url, network_log)
