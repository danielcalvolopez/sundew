import re

from qa.config import load_agents, load_flows, load_manifest, prompt_sha
from qa.models import Category
from tests.conftest import ROOT


def test_conduit_manifest_has_10_dev_and_6_to_8_test_bugs():
    planted = [b for b in load_manifest("conduit").bugs if b.kind == "planted"]
    assert sum(b.split == "dev" for b in planted) == 10
    assert 6 <= sum(b.split == "test" for b in planted) <= 8


def test_test_split_flags_are_opaque():
    assert all(re.fullmatch(r"t\d{2}", b.flag) for b in load_manifest("conduit").bugs if b.split == "test")


def test_every_bug_reached_by_existing_flow():
    flows, _ = load_flows("conduit")
    assert all(b.reached_by in flows for b in load_manifest("conduit").bugs)


def test_all_six_categories_present():
    assert {b.category for b in load_manifest("conduit").bugs if b.kind == "planted"} == set(Category)


def test_flows_and_limits():
    flows, limits = load_flows("conduit")
    assert list(flows) == ["f1", "f2", "f3", "f4"]
    assert limits.max_steps == 80


def test_agents_have_existing_prompt_files():
    agents = load_agents()
    assert {"v1-haiku", "v1-sonnet"} <= set(agents)
    assert all((ROOT / a.prompt_file).is_file() for a in agents.values())


def test_prompt_sha_stable():
    path = load_agents()["v1-haiku"].prompt_file
    assert prompt_sha(path) == prompt_sha(path)
    assert len(prompt_sha(path)) == 12


def test_flows_never_point_at_a_bug():
    # spec 6.8: a flow is a user journey; it must not tell the agent what to verify
    for app in ("conduit", "shop", "dashboard"):
        flows, _ = load_flows(app)
        for text in flows.values():
            assert not [w for w in ("check", "verify", "make sure", "confirm") if w in text.lower()], text


def test_shop_flows_each_end_signed_out():
    flows, _ = load_flows("shop")
    assert all(text.endswith("sign out.") for text in flows.values()), flows


def test_manifests_declare_how_to_reach_the_app():
    apps = sorted(p.parent.name for p in (ROOT / "benchmark").glob("*/manifest.yaml"))
    assert {"conduit", "shop", "dashboard"} <= set(apps)
    manifests = [load_manifest(a) for a in apps]
    assert all(m.host_url and m.sandbox_url and m.ready_paths for m in manifests)
    assert all(m.sandbox_url == f"http://{m.app}:8080" for m in manifests)
    ports = [m.host_url.rsplit(":", 1)[1] for m in manifests]
    assert len(ports) == len(set(ports))


def test_shop_manifest_has_10_dev_and_6_to_8_test_bugs():
    planted = [b for b in load_manifest("shop").bugs if b.kind == "planted"]
    dev = [b for b in planted if b.split == "dev"]
    test = [b for b in planted if b.split == "test"]
    assert len(dev) == 10 and {b.category for b in dev} == set(Category)
    assert 6 <= len(test) <= 8 and len(dev) + len(test) == len(planted)
    assert all(b.flag == b.id for b in planted)
    assert len({b.category for b in test}) >= 4
    assert sum(b.difficulty == "main_path" for b in test) >= 2
    assert sum(b.difficulty == "deep" for b in test) >= 2
    assert sum(b.category == Category.layout for b in test) <= 1


def test_shop_test_flags_are_opaque():
    test = [b for b in load_manifest("shop").bugs if b.split == "test"]
    assert test and all(re.fullmatch(r"t\d{2}", b.id) and b.flag == b.id for b in test)


def test_v3_prompt_is_v2_plus_one_section():
    v2, v3 = ((ROOT / f"src/qa/prompts/agent_v{n}.md").read_text() for n in (2, 3))
    assert v3.startswith(v2)
    added = v3[len(v2):]
    assert added.count("Negative form probes:") == 1 and "Test plan:" not in added


def test_dashboard_manifest_has_12_to_15_planted_test_bugs():
    flows, _ = load_flows("dashboard")
    bugs = load_manifest("dashboard").bugs
    planted = [b for b in bugs if b.kind == "planted"]
    assert 12 <= len(planted) <= 15 and all(b.split == "test" for b in planted)
    assert all(re.fullmatch(r"t\d{2}", b.id) and b.flag == b.id for b in planted)
    assert {b.category for b in planted} == set(Category)
    assert sum(b.difficulty == "main_path" for b in planted) >= 4
    assert sum(b.difficulty == "deep" for b in planted) >= 4
    assert all(b.viewport == "mobile" for b in planted if b.category == Category.layout)
    assert all(b.reached_by in flows for b in bugs)
