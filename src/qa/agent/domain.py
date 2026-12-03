from urllib.parse import urljoin, urlsplit

DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin(url: str) -> tuple[str, str | None, int | None] | None:
    parts = urlsplit(url)
    if parts.scheme not in DEFAULT_PORTS or "\\" in url or parts.username is not None:
        return None
    try:
        port = parts.port or DEFAULT_PORTS[parts.scheme]
    except ValueError:
        return None
    return parts.scheme, parts.hostname, port


def is_allowed(url: str, target_url: str) -> bool:
    target = _origin(target_url)
    return target is not None and _origin(urljoin(target_url, url)) == target
