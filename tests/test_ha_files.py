"""Consistency checks for the Home Assistant package, dashboard and manifests."""

import re
from pathlib import Path

import pytest
import yaml

ROOT      = Path(__file__).resolve().parent.parent
PACKAGE   = (ROOT / "packages/portfolio.yaml").read_text(encoding="utf-8")
DASHBOARD = (ROOT / "lovelace/dashboard.yaml").read_text(encoding="utf-8")
COLLECTOR = (ROOT / "portfolio_collector/collector.py").read_text(encoding="utf-8")


def test_versions_match():
    versions = {yaml.safe_load((ROOT / p).read_text(encoding="utf-8"))["version"]
                for p in ("config.yaml", "portfolio_collector/config.yaml")}
    versions |= set(re.findall(r'(?:Add-on v|Collector v|version"?\]?\s*[:=]\s*")(\d+\.\d+\.\d+)', COLLECTOR))
    assert len(versions) == 1
    version = versions.pop()
    for name in ("CHANGELOG.md", "portfolio_collector/CHANGELOG.md"):
        assert f"## [{version}]" in (ROOT / name).read_text(encoding="utf-8")


def test_addon_options_match_schema():
    config = yaml.safe_load((ROOT / "portfolio_collector/config.yaml").read_text(encoding="utf-8"))
    assert set(config["options"]) == set(config["schema"])


def test_image_contains_every_module():
    dockerfile = (ROOT / "portfolio_collector/Dockerfile").read_text(encoding="utf-8")
    for module in (ROOT / "portfolio_collector").glob("*.py"):
        assert module.name in dockerfile


@pytest.mark.parametrize("text", [PACKAGE, DASHBOARD])
def test_rest_commands_exist(text):
    defined = set(yaml.safe_load(PACKAGE)["rest_command"])
    assert set(re.findall(r"service: rest_command\.(\w+)", text)) <= defined


def test_dashboard_entities_exist():
    package = yaml.safe_load(PACKAGE)
    slug = lambda name: re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    known = {f"sensor.{slug(s['name'])}" for s in package["rest"][0]["sensor"]}
    for block in package["template"]:
        for kind, items in block.items():
            known |= {f"{kind}.{slug(i['name'])}" for i in items}
    for domain in ("input_boolean", "input_select", "input_number"):
        known |= {f"{domain}.{key}" for key in package[domain]}
    yaml.safe_load(DASHBOARD)
    used = set(re.findall(r"\b((?:binary_)?sensor|input_\w+)\.(portfolio_\w+|benchmark_\w+)", DASHBOARD))
    assert {".".join(u) for u in used} <= known


def test_execution_uses_the_reviewed_plan():
    url = yaml.safe_load(PACKAGE)["rest_command"]["approve_and_execute_rebalance"]["url"]
    assert "latest" not in url and "as_of" in url
