"""The public replay and Vercel settings must work without access to a local cluster."""

import json
from pathlib import Path
import subprocess
import sys
import tomllib

from fastapi.testclient import TestClient
import pytest

from backend.intake_demo import create_app
from hydroshield import __version__
from hydroshield.redis_link import redis_address
from scripts import static_pages
from scripts import benchmark_regional as bench

ROOT = Path(__file__).resolve().parents[1]


def test_python_node_and_vercel_versions_match():
    for folder in (".", "deploy/vercel"):
        project = tomllib.loads((ROOT / folder / "pyproject.toml").read_text())["project"]
        assert project["version"] == __version__
    for folder in ("frontend", "frontend/terminal"):
        assert json.loads((ROOT / folder / "package.json").read_text())["version"] == __version__
    assert (ROOT / "deploy/vercel/.python-version").read_text().strip() == "3.12"


def test_preview_excludes_shared_visitor_state(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("REDIS_URL", "rediss://invalid.example")
    monkeypatch.setenv("OTHER_REDIS_URL", "rediss://invalid.example")
    assert redis_address() is None
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert redis_address() == "rediss://invalid.example"


def test_hosted_app_has_no_connection_or_cluster_routes(tmp_path, monkeypatch):
    monkeypatch.delenv("HYDROSHIELD_CLUSTER", raising=False)
    db = tmp_path / "example.sqlite3"
    with TestClient(create_app(db, public_demo=True), base_url="https://localhost") as client:
        assert client.get("/health").status_code == 200
        assert client.get("/demo/plugins").status_code == 404
        assert client.get("/demo/replay/performance").status_code == 404
        assert client.post("/demo/plugins/discharge/connect").status_code == 404
        assert client.get("/demo/cluster/regional-water").status_code == 404
    assert not db.with_suffix(".plugins.sqlite3").exists()
    monkeypatch.setenv("HYDROSHIELD_CLUSTER", "1")
    with pytest.raises(RuntimeError, match="public demo"):
        create_app(db, public_demo=True)


def test_hosted_bundle_keeps_replay_and_excludes_local_workers(tmp_path):
    files = subprocess.check_output(
        [sys.executable, "scripts/bundle_files.py", "deploy/vercel/api/index.py", "deploy/vercel/api/agents.py"],
        cwd=ROOT, text=True,
    ).splitlines()
    assert "backend/intake_demo.py" in files
    assert not any(f.startswith("backend/cluster/") for f in files)
    if not (static_pages.DEMO / static_pages.PAGE).is_file():
        pytest.skip("Prepare the dashboard first")
    public = tmp_path / "public"
    static_pages.build(public)
    page = (public / "index.html").read_text()
    assert 'name="hs-hosted" content="public"' in page
    assert 'name="hs-cluster"' not in page
    assert "regional-results." in page and "regional-validation." in page
    receipt = json.loads(bench.OUTPUT.read_text().split(" = ", 1)[1].rstrip(";\n"))
    assert receipt["rules"] == bench.PIN
    assert set(receipt["cities"]) == {"br", "th", "bkk"}
    for city in receipt["cities"].values():
        assert city["rust"] == bench.summary(city["cases"], "rust")
        assert city["baseline"] == bench.summary(city["cases"], "baseline")
