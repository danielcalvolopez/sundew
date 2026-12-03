import asyncio
import base64
import binascii
import hashlib
import hmac
import ipaddress
import os
import socket
import sys
from collections.abc import Callable
from urllib.parse import urlsplit

MAX_LINE = 8192
MAX_HEADERS = 64
MAX_CONNECTIONS = 256
HEAD_TIMEOUT_S = 10
CONNECT_TIMEOUT_S = 10
IDLE_TIMEOUT_S = 300
DROPPED_HEADERS = {"proxy-authorization", "proxy-connection", "connection", "keep-alive"}


def _digest(secret: bytes, host: str, port: int) -> str:
    return hmac.new(secret, f"{host.lower()}:{port}".encode(), hashlib.sha256).hexdigest()


def proxy_credentials(secret: bytes, host: str, port: int) -> tuple[str, str]:
    return host, f"{port}.{_digest(secret, host, port)}"


def authorise(secret: bytes, proxy_authorization: str | None, host: str, port: int) -> bool:
    scheme, _, token = (proxy_authorization or "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        user, _, password = base64.b64decode(token.strip(), validate=True).decode().rpartition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    expected = proxy_credentials(secret, host, port)
    return user.lower() == host.lower() and hmac.compare_digest(password.encode(), expected[1].encode())


class Refused(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


def _log(message: str) -> None:
    print(f"proxy: {message}", file=sys.stderr, flush=True)


async def _reply(writer: asyncio.StreamWriter, status: int, reason: str, extra: str = "") -> None:
    phrase = {403: "Forbidden", 407: "Proxy Authentication Required"}.get(status, "Bad Request" if status == 400 else "Error")
    body = f"{reason}\n".encode()
    head = f"HTTP/1.1 {status} {phrase}\r\n{extra}Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    writer.write(head.encode() + body)
    await writer.drain()


async def _read_head(reader: asyncio.StreamReader) -> tuple[str, str, str, list[tuple[str, str]]]:
    async def line() -> str:
        try:
            raw = await reader.readline()
        except ValueError:
            raise Refused(431, "request line or header too large") from None
        if not raw.endswith(b"\n"):
            raise Refused(400, "incomplete request")
        return raw.decode("latin-1").rstrip("\r\n")

    parts = (await line()).split(" ")
    if len(parts) != 3:
        raise Refused(400, "malformed request line")
    headers: list[tuple[str, str]] = []
    while current := await line():
        if len(headers) >= MAX_HEADERS:
            raise Refused(431, "too many headers")
        name, sep, value = current.partition(":")
        if not sep:
            raise Refused(400, "malformed header")
        headers.append((name.strip(), value.strip()))
    return parts[0], parts[1], parts[2], headers


def _target(method: str, target: str) -> tuple[str, int, str]:
    """(host, port, origin-form path) of the request; CONNECT has no path."""
    if method == "CONNECT":
        host, _, port = target.rpartition(":")
        if not host or not port.isdigit():
            raise Refused(400, "CONNECT needs host:port")
        return host.strip("[]"), int(port), ""
    url = urlsplit(target)
    if url.scheme != "http" or not url.hostname:
        raise Refused(400, "only absolute http:// targets are proxied")
    try:
        port = url.port or 80
    except ValueError:
        raise Refused(400, "bad port") from None
    return url.hostname, port, (url.path or "/") + (f"?{url.query}" if url.query else "")


async def _connect(host: str, port: int, allow_ip: Callable) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Resolve once; every address must pass allow_ip, and only those checked addresses are connected to."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise Refused(403, "host does not resolve") from None
    addresses = [info[4][0] for info in infos]
    if not addresses:
        raise Refused(403, "host does not resolve")
    for address in addresses:
        if not allow_ip(ipaddress.ip_address(address.split("%")[0])):
            raise Refused(403, "target address is not allowed")
    for address in addresses:
        try:
            return await asyncio.wait_for(asyncio.open_connection(address, port), CONNECT_TIMEOUT_S)
        except (OSError, TimeoutError):
            continue
    raise Refused(502, "target unreachable")


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await asyncio.wait_for(reader.read(65536), IDLE_TIMEOUT_S):
            writer.write(data)
            await writer.drain()
    except (OSError, TimeoutError):
        pass
    finally:
        try:
            writer.write_eof()
        except (OSError, RuntimeError):
            pass


async def _handle(secret: bytes, allow_ip: Callable, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    upstream = None
    try:
        method, target, version, headers = await asyncio.wait_for(_read_head(reader), HEAD_TIMEOUT_S)
        host, port, path = _target(method, target)
        header = next((v for k, v in headers if k.lower() == "proxy-authorization"), None)
        if header is None:
            await _reply(writer, 407, "proxy credentials required", 'Proxy-Authenticate: Basic realm="sundew"\r\n')
            return
        if not authorise(secret, header, host, port):
            raise Refused(403, f"credentials do not allow {host}:{port}")
        up_reader, upstream = await _connect(host, port, allow_ip)
        if method == "CONNECT":
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        else:
            kept = "".join(f"{k}: {v}\r\n" for k, v in headers if k.lower() not in DROPPED_HEADERS)
            upstream.write(f"{method} {path} {version}\r\n{kept}Connection: close\r\n\r\n".encode("latin-1"))
        await asyncio.gather(_pipe(reader, upstream), _pipe(up_reader, writer))
    except Refused as e:
        _log(f"{e.status} {e.reason}")
        await _reply(writer, e.status, e.reason)
    except (OSError, TimeoutError, asyncio.IncompleteReadError):
        pass
    finally:
        for w in (upstream, writer):
            if w is not None:
                w.close()


async def _start(secret: bytes, port: int, allow_ip: Callable) -> asyncio.Server:
    active = 0

    async def on_connect(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal active
        if active >= MAX_CONNECTIONS:
            writer.close()
            return
        active += 1
        try:
            await _handle(secret, allow_ip, reader, writer)
        finally:
            active -= 1

    return await asyncio.start_server(on_connect, "0.0.0.0", port, limit=MAX_LINE)


async def serve(secret: bytes, port: int = 3128, allow_ip: Callable = lambda ip: ip.is_global) -> None:
    # ponytail: no keep-alive; one request per connection for plain HTTP, add keep-alive if a real target is slow.
    server = await _start(secret, port, allow_ip)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(serve(os.environ["PROXY_SECRET"].encode(), int(os.environ.get("PROXY_PORT", "3128"))))
