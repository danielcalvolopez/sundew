import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from qa.agent.browser import new_session
from qa.models import Viewport
from qa.proxy.main import _start, authorise, proxy_credentials

SECRET = b"s3cret"


def basic(secret: bytes, host: str, port: int) -> str:
    user, password = proxy_credentials(secret, host, port)
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


async def upstream(seen: list[bytes]):
    async def handle(reader, writer):
        data = await reader.readuntil(b"\r\n\r\n")
        seen.append(data)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nhi")
        await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


async def ask(proxy_port: int, request: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
    writer.write(request)
    await writer.drain()
    data = await asyncio.wait_for(reader.read(), 5)
    writer.close()
    return data


def run_with_proxy(test, allow_ip=lambda ip: True):
    async def main():
        seen: list[bytes] = []
        up = await upstream(seen)
        proxy = await _start(SECRET, 0, allow_ip)
        try:
            await test(up.sockets[0].getsockname()[1], proxy.sockets[0].getsockname()[1], seen)
        finally:
            proxy.close()
            up.close()

    with ThreadPoolExecutor(1) as pool:  # the session's Playwright fixture can leave a loop running in this thread
        pool.submit(asyncio.run, main()).result()


def test_authorise_is_bound_to_host_and_port():
    ok = basic(SECRET, "Example.com", 443)
    assert authorise(SECRET, ok, "example.COM", 443)
    assert not authorise(SECRET, ok, "example.com", 80)
    assert not authorise(SECRET, ok, "other.com", 443)
    assert not authorise(b"other", ok, "example.com", 443)
    assert not authorise(SECRET, "Basic !!!", "example.com", 443)
    assert not authorise(SECRET, None, "example.com", 443)


def test_connect_with_a_valid_token_tunnels():
    async def test(up_port, proxy_port, seen):
        auth = basic(SECRET, "127.0.0.1", up_port)
        req = f"CONNECT 127.0.0.1:{up_port} HTTP/1.1\r\nProxy-Authorization: {auth}\r\n\r\n".encode()
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
        writer.write(req)
        assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")
        writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        assert b"hi" in await asyncio.wait_for(reader.read(), 5)
        writer.close()

    run_with_proxy(test)


def test_plain_http_is_forwarded_in_origin_form():
    async def test(up_port, proxy_port, seen):
        auth = basic(SECRET, "127.0.0.1", up_port)
        req = (f"GET http://127.0.0.1:{up_port}/a?b=1 HTTP/1.1\r\nHost: 127.0.0.1:{up_port}\r\n"
               f"Proxy-Authorization: {auth}\r\nProxy-Connection: keep-alive\r\n\r\n").encode()
        assert (await ask(proxy_port, req)).endswith(b"hi")
        sent = seen[0].decode().lower()
        assert sent.startswith("get /a?b=1 http/1.1")
        assert "connection: close" in sent
        assert "proxy-" not in sent

    run_with_proxy(test)


def test_another_host_is_refused():
    async def test(up_port, proxy_port, seen):
        auth = basic(SECRET, "example.com", up_port)
        reply = await ask(proxy_port, f"CONNECT 127.0.0.1:{up_port} HTTP/1.1\r\nProxy-Authorization: {auth}\r\n\r\n".encode())
        assert reply.startswith(b"HTTP/1.1 403")

    run_with_proxy(test)


def test_another_port_is_refused():
    async def test(up_port, proxy_port, seen):
        auth = basic(SECRET, "127.0.0.1", up_port)
        reply = await ask(proxy_port, f"CONNECT 127.0.0.1:{up_port + 1} HTTP/1.1\r\nProxy-Authorization: {auth}\r\n\r\n".encode())
        assert reply.startswith(b"HTTP/1.1 403")

    run_with_proxy(test)


def test_a_bad_or_missing_token_is_refused():
    async def test(up_port, proxy_port, seen):
        target = f"CONNECT 127.0.0.1:{up_port} HTTP/1.1\r\n"
        bad = basic(b"wrong", "127.0.0.1", up_port)
        assert (await ask(proxy_port, f"{target}Proxy-Authorization: {bad}\r\n\r\n".encode())).startswith(b"HTTP/1.1 403")
        missing = await ask(proxy_port, f"{target}\r\n".encode())
        assert missing.startswith(b"HTTP/1.1 407")
        assert b'Proxy-Authenticate: Basic realm="sundew"' in missing

    run_with_proxy(test)


def test_private_and_link_local_targets_are_refused_even_with_a_valid_token():
    async def test(up_port, proxy_port, seen):
        for host in ("127.0.0.1", "169.254.169.254", "10.0.0.5", "localhost"):
            auth = basic(SECRET, host, up_port)
            reply = await ask(proxy_port, f"CONNECT {host}:{up_port} HTTP/1.1\r\nProxy-Authorization: {auth}\r\n\r\n".encode())
            assert reply.startswith(b"HTTP/1.1 403"), host
        assert seen == []

    run_with_proxy(test, allow_ip=lambda ip: ip.is_global)


def test_every_resolved_address_must_be_allowed(monkeypatch):
    async def test(up_port, proxy_port, seen):
        import socket

        async def fake_getaddrinfo(host, port, **kw):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
        auth = basic(SECRET, "mixed.test", 443)
        reply = await ask(proxy_port, f"CONNECT mixed.test:443 HTTP/1.1\r\nProxy-Authorization: {auth}\r\n\r\n".encode())
        assert reply.startswith(b"HTTP/1.1 403")

    run_with_proxy(test, allow_ip=lambda ip: ip.is_global)


def test_an_oversized_request_line_is_refused():
    async def test(up_port, proxy_port, seen):
        reply = await ask(proxy_port, b"GET http://" + b"a" * 20_000 + b" HTTP/1.1\r\n\r\n")
        assert reply.startswith(b"HTTP/1.1 431")

    run_with_proxy(test)


def test_new_session_passes_the_proxy_to_the_context():
    class Page:
        context = SimpleNamespace(route=lambda *a: None, route_web_socket=lambda *a: None, on=lambda *a: None)

        def on(self, *a):
            pass

    seen = {}

    def new_context(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(new_page=Page)

    proxy = {"server": "http://p:3128", "username": "u", "password": "x"}
    new_session(SimpleNamespace(new_context=new_context), "http://t/", Viewport.desktop, proxy=proxy)
    assert seen["proxy"] == proxy
