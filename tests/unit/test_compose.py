import yaml

from tests.conftest import ROOT


def test_published_ports_bind_to_localhost_only():
    # Postgres uses a dev password (qa:qa); nothing here should be reachable from the LAN.
    for path in [ROOT / "docker-compose.yml", ROOT / "apps/conduit/docker-compose.yml",
                 ROOT / "apps/shop/docker-compose.yml", ROOT / "apps/dashboard/docker-compose.yml"]:
        services = yaml.safe_load(path.read_text())["services"]
        for name, svc in services.items():
            for port in svc.get("ports", []):
                assert str(port).startswith("127.0.0.1:"), f"{path.name}:{name} publishes {port}"
