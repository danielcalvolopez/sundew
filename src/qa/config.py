import hashlib
import re
from pathlib import Path

import yaml

from qa.models import AgentVersion, Bug, Limits, Manifest

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmark"


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def load_manifest(app: str) -> Manifest:
    return Manifest.model_validate(_yaml(BENCHMARK / app / "manifest.yaml"))


def load_flows(app: str) -> tuple[dict[str, str], Limits]:
    data = _yaml(BENCHMARK / app / "flows.yaml")
    return data["flows"], Limits.model_validate(data["limits"])


def load_agents() -> dict[str, AgentVersion]:
    return {a["name"]: AgentVersion.model_validate(a) for a in _yaml(BENCHMARK / "agents.yaml")}


def prompt_sha(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()[:12]


def load_injections(app: str) -> list[Bug]:
    injections = [Bug.model_validate(b) for b in _yaml(BENCHMARK / app / "injections.yaml")]
    taken = {b.flag for b in load_manifest(app).bugs}
    for b in injections:
        if b.kind != "injection" or not re.fullmatch(r"i\d{2}", b.flag) or b.flag in taken:
            raise ValueError(f"injection {b.id}: needs kind injection and an opaque flag not used by the manifest")
    return injections
