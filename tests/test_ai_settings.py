"""Keys from the environment stay secret, and a public site never spends them unless its owner turned that on."""

import json
import os
import re
import subprocess
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, ValidationError

pytest.importorskip("flask")
pytest.importorskip("langgraph")
from backend.agents.http_input import RequestError  # noqa: E402
from backend.agents.providers import Providers  # noqa: E402
from backend.agents.settings import ServerKey, Settings, env_file, is_public, main, open_to_others, read_settings  # noqa: E402
from tests.agent_mocks import openrouter_tools  # noqa: E402
from tests.test_agents import CAUTIOUS, KEY, make, provider, review  # noqa: E402, F401

ROOT = Path(__file__).resolve().parents[1]
DEEPSEEK_KEY, GEMINI_KEY, TOKEN = "sk-" + "d" * 32, "AQ." + "b" * 40, "t" * 30


def deepseek(seen, triage=CAUTIOUS, status=200, balance=True):
    def handle(request):
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "secret provider text"}})
        if request.url.path == "/user/balance":
            return httpx.Response(200, json={"is_available": balance})
        body = json.loads(request.content)
        reply = openrouter_tools(body, lambda final: {"concern": "NONE", "cited_fact_ids": ["C1"]} if final["name"] == "raise_concern" else triage)
        if [tool["function"]["name"] for tool in body["tools"]] == ["answer"]:
            fields = body["tools"][0]["function"]["parameters"]["properties"]
            answer = ({"answer": "A reading is missing.", "citations": [1], "scope": "ANSWERED"} if "citations" in fields
                      else {name: spec["enum"][0] for name, spec in fields.items()})
            reply = openrouter_tools({**body, "tools": [{"function": {"name": "propose_action"}}]}, answer)
            reply["choices"][0]["message"]["tool_calls"][0]["function"]["name"] = "answer"
        return httpx.Response(200, json=reply)
    return httpx.MockTransport(handle)


def test_a_key_never_shows_in_text_errors_or_json(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", DEEPSEEK_KEY)
    settings = read_settings()
    assert DEEPSEEK_KEY not in f"{settings!r}{settings}{settings.model_dump_json()}{settings.model_dump()}"
    assert settings.names_set() == ["DEEPSEEK_API_KEY"]
    monkeypatch.setenv("HYDROSHIELD_AI_PROVIDER", KEY)  # A key typed in the wrong place.
    with pytest.raises(ValidationError) as failed:
        read_settings()
    assert KEY not in str(failed.value)


def test_the_env_file_is_read_and_checked(tmp_path, monkeypatch, capsys):
    path = tmp_path / ".env"
    path.write_text(f"GEMINI_API_KEY={GEMINI_KEY}\nOPENROUTER_API_KEY=\nDEEPSEEK_API_KEY={DEEPSEEK_KEY}\nOTHER=1\n")
    monkeypatch.setenv("HYDROSHIELD_ENV_FILE", str(path))
    path.chmod(0o644)
    assert open_to_others(path) and read_settings().chosen()[0] == "Gemini"
    monkeypatch.setenv("HYDROSHIELD_AI_PROVIDER", "deepseek")
    main()
    shown = capsys.readouterr().out
    assert "GEMINI_API_KEY, DEEPSEEK_API_KEY" in shown and "chmod 600" in shown and "in use   DeepSeek" in shown
    assert GEMINI_KEY not in shown and DEEPSEEK_KEY not in shown
    path.chmod(0o600)
    assert not open_to_others(path)
    monkeypatch.setenv("VERCEL", "1")
    assert env_file() is None


def test_request_key_first_then_environment_then_rules(make, monkeypatch):  # noqa: F811
    assert review(make()).json["mode"] == "RULES_ONLY"
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    seen = []
    client = make(provider(triage=CAUTIOUS, seen=seen))
    assert client.get("/api/state").json["key_source"] == "server"
    assert client.get("/api/overview").json["key"] == {"set": True, "source": "environment", "server_key": "LOCAL"}
    assert review(client).json["mode"] == "AI_ASSISTED" and seen[-1].headers["authorization"] == f"Bearer {KEY}"
    own = "sk-or-v1-" + "e" * 32
    client.post("/api/review", json={"case_id": "INTAKE-01", "question": ""}, headers={"X-AI-Key": own})
    assert seen[-1].headers["authorization"] == f"Bearer {own}"


def test_an_environment_key_never_reaches_a_log_or_a_reply(make, monkeypatch, caplog, tmp_path):  # noqa: F811
    monkeypatch.setenv("DEEPSEEK_API_KEY", DEEPSEEK_KEY)
    client = make(deepseek([]))
    with caplog.at_level("DEBUG"):
        replies = [review(client).text, *(client.get(f"/api/{name}").text for name in ("state", "overview", "events", "runs", "metrics"))]
    written = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert DEEPSEEK_KEY not in "".join(replies) + caplog.text and DEEPSEEK_KEY.encode() not in written


@pytest.mark.parametrize("extra", [{}, {"HYDROSHIELD_ALLOW_SERVER_KEY": "1"}, {"HYDROSHIELD_ACCESS_TOKEN": TOKEN},
                                   {"HYDROSHIELD_ALLOW_SERVER_KEY": "1", "HYDROSHIELD_ACCESS_TOKEN": "short"}])
def test_a_public_site_ignores_the_environment_key(make, monkeypatch, extra):  # noqa: F811
    seen = []
    for name, value in {"OPENROUTER_API_KEY": KEY, "HYDROSHIELD_AGENT_KEY_MODE": "header", **extra}.items():
        monkeypatch.setenv(name, value)
    client = make(provider(seen=seen))
    sent = {"X-Access-Token": extra.get("HYDROSHIELD_ACCESS_TOKEN", "guess")}
    reply = client.post("/api/review", json={"case_id": "INTAKE-01", "question": ""}, headers=sent)
    assert reply.json["mode"] == "RULES_ONLY" and not seen
    assert client.get("/api/overview").json["key"] == {"set": False, "source": "none", "server_key": "OFF"}


def test_a_public_server_key_needs_the_token_and_has_limits(make, monkeypatch):  # noqa: F811
    for name, value in {"OPENROUTER_API_KEY": KEY, "HYDROSHIELD_AGENT_KEY_MODE": "header", "HYDROSHIELD_ALLOW_SERVER_KEY": "1",
                        "HYDROSHIELD_ACCESS_TOKEN": TOKEN, "HYDROSHIELD_SERVER_KEY_CALLS_PER_HOUR": "2"}.items():
        monkeypatch.setenv(name, value)
    client = make(provider(triage=CAUTIOUS))

    def ask(token=None):
        return client.post("/api/review", json={"case_id": "INTAKE-01", "question": ""}, headers={"X-Access-Token": token} if token else {})
    assert ask().json["mode"] == "RULES_ONLY" and ask("x" * 30).status_code == 401
    assert [ask(TOKEN).status_code for _ in range(3)] == [200, 200, 429]
    client.delete_cookie("hydroshield_agents")  # A new session is still the same caller.
    assert ask(TOKEN).status_code == 429


def test_the_daily_cap_counts_every_call_and_the_list_of_callers_is_bounded(monkeypatch):
    clock = [0.0]
    settings = Settings(openrouter_api_key=KEY, hydroshield_allow_server_key=True, hydroshield_access_token=TOKEN,
                        hydroshield_server_key_tokens_per_day=5000)
    own = ServerKey(settings, True, lambda name, key: True, lambda: clock[0])
    key = own.key(TOKEN)
    own.spend(key, "a")
    own.used(SecretStr(KEY), 9999)  # The visitor's own key is not counted, even if it looks the same.
    own.used(key, 1500)
    own.spend(key, "b")
    own.used(key, None)
    with pytest.raises(RequestError, match="daily"):
        own.spend(key, "c")
    monkeypatch.setattr("backend.agents.settings.CLIENTS", 2)
    busy = ServerKey(settings, True, lambda name, key: True, lambda: clock[0])
    busy.spend(busy.key(TOKEN), "a"), busy.spend(busy.key(TOKEN), "b")
    with pytest.raises(RequestError, match="busy"):
        busy.spend(busy.key(TOKEN), "c")
    clock[0] = 3601
    busy.spend(busy.key(TOKEN), "c")


@pytest.mark.parametrize("env, public", [({}, False), ({"VERCEL": "1"}, True), ({"RAILWAY_ENVIRONMENT": "production"}, True),
                                         ({"HYDROSHIELD_AGENT_BIND": "0.0.0.0:8790"}, True), ({"HYDROSHIELD_AGENT_BIND": ":8790"}, True),
                                         ({"HYDROSHIELD_AGENT_BIND": "0.0.0.0:8790", "HYDROSHIELD_PRIVATE_NETWORK": "1"}, False)])
def test_a_service_that_others_can_reach_counts_as_public(monkeypatch, env, public):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert is_public(False, ()) is public and is_public(True, ()) and is_public(False, ("*.vercel.app",))


def test_deepseek_runs_both_agents_hydro_and_the_live_test(make):  # noqa: F811
    seen = []
    client = make(deepseek(seen, triage={"action": "CHECK_SENSOR_FEED", "cited_fact_ids": ["R2"], "question_scope": "NO_QUESTION"}))
    saved = client.post("/api/key", json={"key": DEEPSEEK_KEY}).json
    assert (saved["provider"], saved["model"], seen[0].url) == ("DeepSeek", "deepseek-flash", "https://api.deepseek.com/user/balance")
    held = review(client, "INTAKE-02").json
    assert (held["mode"], held["hold"], [item["provider"] for item in held["usage"]]) == ("AI_ASSISTED", True, ["DeepSeek"] * 2)
    body = json.loads(seen[-1].content)
    assert (body["thinking"], body["tool_choice"]) == ({"type": "disabled"}, "required") and "provider" not in body
    assert {str(request.url.host) for request in seen} == {"api.deepseek.com"}
    assert client.post("/api/live-test", json={"route": "strict"}).json["status"] == "PASS"
    assert client.post("/api/hydro/chat", json={"message": "Why is INTAKE-02 on hold?"}).json["mode"] == "AI_ASSISTED"
    assert client.get("/api/overview").json["ai"][2]["calls"] >= 6


@pytest.mark.parametrize("status, words", [(401, "rejected the API key"), (402, "no balance"), (429, "rate limiting"), (503, "overloaded")])
def test_deepseek_errors_are_explained_without_its_text(make, status, words):  # noqa: F811
    reply = make(deepseek([], status=status)).post("/api/key", json={"key": DEEPSEEK_KEY})
    assert reply.status_code == 502 and words in reply.json["error"] and "secret" not in reply.text
    empty = make(deepseek([], balance=False)).post("/api/key", json={"key": DEEPSEEK_KEY})
    assert "no balance" in empty.json["error"]


def test_each_key_format_belongs_to_one_provider():
    found = [Providers().describe(SecretStr(key))["provider"] for key in (KEY, GEMINI_KEY, DEEPSEEK_KEY, "sk-proj-" + "a" * 40, "sk-" + "A" * 48)]
    assert found == ["OpenRouter", "Gemini", "DeepSeek", None, None]


@pytest.mark.parametrize("name, text", [(".env", "A=1"), ("sub/.env.local", ""), ("page.js", f"const key = '{DEEPSEEK_KEY}'"),
                                        ("page.js", f"GEMINI_API_KEY={'x' * 20}")])
def test_the_build_fails_with_a_planted_env_file_or_key(tmp_path, name, text):
    def check():
        return subprocess.run(["bash", "scripts/check_secrets.sh", str(tmp_path)], cwd=ROOT, capture_output=True, text=True, check=False)
    (tmp_path / "sub").mkdir()
    (tmp_path / "ok.py").write_text('os.environ.get("GEMINI_API_KEY")')
    assert check().returncode == 0
    (tmp_path / name).write_text(text)
    failed = check()
    assert failed.returncode == 1 and (not text or text not in failed.stdout + failed.stderr)
    build = (ROOT / "scripts/build_vercel.sh").read_text()
    assert "set -euo pipefail" in build and 'bash scripts/check_secrets.sh "$OUT"' in build


def test_env_files_are_ignored_everywhere():
    ignored = subprocess.run(["git", "check-ignore", ".env", ".env.local", "backend/.env"], cwd=ROOT, capture_output=True, text=True, check=False)
    if ignored.returncode == 128:
        pytest.skip("Not a git checkout")
    assert len(ignored.stdout.split()) == 3
    for name in (".vercelignore", "deploy/vercel/.vercelignore", ".dockerignore", "backend/Dockerfile.agents.dockerignore", "backend/Dockerfile.dockerignore"):
        assert ".env" in (ROOT / name).read_text()
    assert "{.env*," in (ROOT / "deploy/vercel/vercel.json").read_text()
    lines = [line for line in (ROOT / ".env.example").read_text().splitlines() if line and not line.startswith("#")]
    assert lines and all(line.endswith("=") for line in lines)


def test_the_example_file_names_every_setting_the_app_reads():
    """Names the app sets for itself, or that a host sets, are left out."""
    own = {"PATH_INFO", "VERCEL", "RAILWAY_ENVIRONMENT", "HYDROSHIELD_COMMIT"}
    read = re.compile(r'(?:getenv|environ(?:\.get|\.setdefault|\.pop)?)[\[(]\s*"([A-Z][A-Z0-9_]+)"')
    found = {name for folder in ("backend", "src", "scripts", "deploy") for path in (ROOT / folder).rglob("*.py")
             if ".venv" not in path.parts for name in read.findall(path.read_text(encoding="utf-8"))}
    listed = set(re.findall(r"^(?:# )?([A-Z][A-Z0-9_]+)=$", (ROOT / ".env.example").read_text(), re.M))
    assert found - own <= listed and {name.upper() for name in Settings.model_fields} <= listed


def test_the_commit_check_stops_a_planted_key(tmp_path):
    if subprocess.run(["which", "gitleaks"], capture_output=True, check=False).returncode:
        pytest.skip("gitleaks is not installed")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
    run = lambda *command: subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=False)  # noqa: E731
    run("git", "init", "-q")
    (tmp_path / ".gitleaks.toml").write_text((ROOT / ".gitleaks.toml").read_text())
    (tmp_path / "ok.py").write_text("x = 1\n")
    run("git", "add", "ok.py")
    hook = str(ROOT / ".githooks/pre-commit")
    assert run("bash", hook).returncode == 0
    (tmp_path / "bad.py").write_text('KEY = "sk-' + "0123456789abcdef" * 2 + '"\n')
    run("git", "add", "bad.py")
    stopped = run("bash", hook)
    assert stopped.returncode != 0 and "0123456789abcdef" not in stopped.stdout + stopped.stderr
    run("git", "rm", "-qf", "bad.py")
    (tmp_path / ".env").write_text("A=1\n")
    run("git", "add", "-f", ".env")
    assert run("bash", hook).returncode == 1
