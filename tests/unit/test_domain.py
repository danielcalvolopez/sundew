import pytest

from qa.agent.domain import is_allowed

T = "http://conduit:8080/"


@pytest.mark.parametrize("url", ["/editor", "http://conduit:8080/x", "#a", "http://CONDUIT:8080/#/login"])
def test_allowed(url):
    assert is_allowed(url, T)


@pytest.mark.parametrize("url", [
    "http://conduit:9000/",
    "https://conduit:8080/",
    "http://evil.example/",
    "http://conduit:8080.evil.example/",
    "http://conduit.evil.example:8080/",
    "javascript:alert(1)",
    "data:text/html,x",
    "file:///etc/passwd",
    "//evil.example/x",
])
def test_rejected(url):
    assert not is_allowed(url, T)


def test_default_https_port_matches():
    assert is_allowed("https://shop.test:443/a", "https://shop.test/")
    assert not is_allowed("http://shop.test/a", "https://shop.test/")


@pytest.mark.parametrize("url", ["http://conduit:8080@evil.example/", "http://evil.example\\@conduit:8080/",
                                 "http://user:pw@conduit:8080/"])
def test_rejected_userinfo_and_backslash(url):
    assert not is_allowed(url, T)
