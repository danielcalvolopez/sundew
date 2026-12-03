import base64

from qa.models import AppVariant, RunRequest
from qa.proxy.main import authorise
from qa.worker.main import _egress_proxy

SECRET = "s3cret"


def request(**kw) -> RunRequest:
    return RunRequest(target_url="https://example.com/app", flows=["f"], agent_version="v1", authorised=True, **kw)


def test_egress_proxy_credentials_authorise_for_target(monkeypatch):
    monkeypatch.setenv("QA_EGRESS_PROXY", "http://proxy.sundew.local:8080")
    monkeypatch.setenv("PROXY_SECRET", SECRET)
    cfg = _egress_proxy(request())
    assert cfg["server"] == "http://proxy.sundew.local:8080"
    header = "Basic " + base64.b64encode(f"{cfg['username']}:{cfg['password']}".encode()).decode()
    assert authorise(SECRET.encode(), header, "example.com", 443)
    assert not authorise(SECRET.encode(), header, "example.com", 80)


def test_egress_proxy_skipped_for_app_variant(monkeypatch):
    monkeypatch.setenv("QA_EGRESS_PROXY", "http://proxy.sundew.local:8080")
    monkeypatch.setenv("PROXY_SECRET", SECRET)
    assert _egress_proxy(request(app_variant=AppVariant(app="shop"))) is None


def test_egress_proxy_unset(monkeypatch):
    monkeypatch.delenv("QA_EGRESS_PROXY", raising=False)
    assert _egress_proxy(request()) is None
