"""Start or resume the private HydroShield cluster on localhost."""
import argparse
import os
from pathlib import Path
from contextlib import contextmanager
import signal
import socket
import subprocess
import sys
import time

from . import profile

PYTHON = sys.executable
ROOT = Path(__file__).resolve().parents[2]


PROFILE = ROOT / "data" / "hydroshield-local"


def base_env():
    # Never import personal provider keys, a hosted database or Compose overrides.
    return {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR", "USER", "VIRTUAL_ENV") if k in os.environ}


def setup(folder, keys, tests=False):
    pg, rd = (18884, 18885) if tests else (18874, 18875)
    db, cache = keys["HS_DB_PASSWORD"], keys["HS_CACHE_PASSWORD"]
    env = base_env()
    env.update({k: v for k, v in keys.items() if k.startswith("HYDROSHIELD_")})
    env.update(PYTHONPATH="src:.", HYDROSHIELD_CLUSTER="1", HF_HUB_OFFLINE="1", HYDROSHIELD_ENV_FILE="",
               DATABASE_URL=f"postgresql://hydroshield:{db}@127.0.0.1:{pg}/hydroshield",
               REDIS_URL=f"redis://:{cache}@127.0.0.1:{rd}/0",
               HYDROSHIELD_OBJECTS=str(folder / "objects"),
               HYDROSHIELD_AGENT_STATE=str(folder / "agents"),
               HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT="outputs/HydroShield-public-study-v5.json",
               HYDROSHIELD_SHARED_REVIEW_SUMMARY="outputs/Station-replay/shared/summary.json",
               HYDROSHIELD_A2A_URL="http://127.0.0.1:8870/edge/a2a/v1",
               HYDROSHIELD_COMMIT=subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip() + "-changed")
    compose = ["docker", "compose", "--env-file", "/dev/null", "-p", folder.name,
               "-f", "deploy/cluster/compose.yaml"]
    return env, compose, dict(base_env(), HS_DB_PASSWORD=db, HS_CACHE_PASSWORD=cache, HS_DB_PORT=str(pg), HS_CACHE_PORT=str(rd))


def check_ports(ports):
    for port in ports:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise profile.ProfileError(f"Port {port} is already in use. Leave the existing service running.")


@contextmanager
def stores(folder, *, tests=False):
    """Hold the profile lock until all clients and both stores have stopped."""
    with profile.locked(folder):
        volumes = subprocess.check_output(["docker", "volume", "ls", "--format", "{{.Name}}"],
                                          env=base_env(), text=True)
        keys, digest = profile.credentials(folder, set(volumes.splitlines()))
        env, compose, docker_env = setup(folder, keys, tests)
        running = subprocess.check_output([*compose, "ps", "--status", "running", "--services"],
                                          env=docker_env, text=True).splitlines()
        ports = {"postgres": "HS_DB_PORT", "redis": "HS_CACHE_PORT"}
        check_ports(int(docker_env[key]) for service, key in ports.items() if service not in running)
        try:
            subprocess.run([*compose, "up", "--wait", "--pull", "never"], check=True, env=docker_env)
            subprocess.run([PYTHON, "-c", "from hydroshield.cluster import validate; validate(); "
                            "from backend.cluster.db import initialize; initialize()"], env=env, check=True)
            profile.initialized(folder, digest)
            yield env
        finally:
            subprocess.run([*compose, "stop"], env=docker_env, check=True)


def remove(folder):
    """Delete the containers and volumes of one isolated test profile. Only names that start with hs-test- or hs-restart-."""
    if not folder.name.startswith(("hs-test-", "hs-restart-")):
        raise ValueError("Only an isolated test profile can be removed.")
    # Compose needs the variables to read the file. The values don't matter here: nothing starts.
    docker_env = dict(base_env(), HS_DB_PASSWORD="unused", HS_CACHE_PASSWORD="unused")
    subprocess.run(["docker", "compose", "--env-file", "/dev/null", "-p", folder.name, "-f", "deploy/cluster/compose.yaml",
                    "down", "--volumes", "--remove-orphans"], env=docker_env, check=True, capture_output=True)


def services(folder):
    for index in (1, 2):
        agent = str(8880 + index)
        yield f"agent-{index}", [PYTHON, "-m", "backend.agents.app"], {
            "HYDROSHIELD_VISION_STATUS_URL": f"http://127.0.0.1:{8870 + index}/edge/v1/vision/readiness",
            "HYDROSHIELD_AGENT_KEY_MODE": "header", "HYDROSHIELD_AGENT_BIND": "127.0.0.1:" + agent,
            "HYDROSHIELD_AGENT_STATE": str(folder / f"agent-{index}")}
        yield f"web-{index}", ["bash", "-c", 'set -a; source tmp/demo-release/release.env; exec "$@"',
              "dashboard", PYTHON, "-m", "backend.intake_demo", "--port", str(8870 + index),
              "--state", str(folder / "intake.sqlite3"), "--edge-api"], {
                  "HYDROSHIELD_AGENTS_URL": "http://127.0.0.1:" + agent}
    for name in ("rust", "ml", "alerts"):
        yield name, [PYTHON, "-m", "backend.cluster.worker", name], {}
    # Our own MCP server on 127.0.0.1:8791, for the Flood and Water Quality plugins. It reads cases from the first agent copy.
    yield "mcp", [PYTHON, "-m", "backend.agents_mcp", "--http"], {"HYDROSHIELD_AGENTS_URL": "http://127.0.0.1:8881"}
    for name, port, factory in (("storage", 8873, "objects:service"), ("gateway", 8870, "gateway:gateway")):
        yield name, [PYTHON, "-m", "uvicorn", "backend.cluster." + factory, "--factory", "--host",
                     "127.0.0.1", "--port", str(port), "--no-proxy-headers", "--no-access-log"], {}


def child_env(name, env, extra):
    """Only the web replicas handle MCP tokens and sign approvals."""
    values = {**env, **extra}
    for suffix in ("MCP_KEY", "JWT_SECRET", "APPROVAL_HMAC_KEY", "ROUTING_KEY", "PROXY_KEY"):
        if name.startswith("web-"):
            continue
        if name.startswith("agent-") and suffix in ("JWT_SECRET", "PROXY_KEY"):
            continue
        if name == "gateway" and suffix == "PROXY_KEY":
            continue
        values.pop("HYDROSHIELD_" + suffix, None)
    from .region import PUBLIC_KEY
    values.pop(PUBLIC_KEY, None)
    if name == "gateway" and PUBLIC_KEY in os.environ:
        values[PUBLIC_KEY] = os.environ[PUBLIC_KEY]
    if name == "storage":
        values.pop("REDIS_URL", None)
    return values


def supervise(folder, env):
    children = {}
    try:
        if not Path("tmp/demo-release/release.env").exists():
            subprocess.run([PYTHON, "scripts/make_rehearsal_release.py", "tmp/demo-release"],
                           env=dict(env, PYTHONPATH="src:.:tests"), check=True)
        processes = {name: (cmd, extra) for name, cmd, extra in services(folder)}
        starts = {key: 0 for key in processes}
        print("Gateway http://localhost:8870/#system", flush=True)
        while True:
            for name, (cmd, extra) in processes.items():
                if name in children and children[name].poll() is None:
                    continue
                if starts[name] >= 4:
                    raise SystemExit(f"Restart limit reached for {name}. Check {folder}/{name}.log")
                with (folder / (name + ".log")).open("ab") as log:
                    child = subprocess.Popen(cmd, env=child_env(name, env, extra), stdout=log, stderr=log)
                children[name] = child
                starts[name] += 1
                (folder / (name + ".pid")).write_text(str(child.pid))
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate()
        for child in children.values():
            child.wait(timeout=25)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-only", action="store_true", help="Run isolated database and restart tests, then stop")
    args = parser.parse_args()
    os.chdir(ROOT)
    os.umask(0o077)
    if args.test_only:
        env = dict(base_env(), HYDROSHIELD_CLUSTER_TEST="1", PYTHONPATH="src:.", HF_HUB_OFFLINE="1")
        raise SystemExit(subprocess.call([PYTHON, "-m", "pytest", "-q", "tests/test_cluster.py",
                                          "tests/test_cluster_restart.py"], env=env))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        check_ports((8870, 8871, 8872, 8873, 8881, 8882, 8791))
        print("Local profile", PROFILE, flush=True)
        with stores(PROFILE) as env:
            supervise(PROFILE, env)
    except profile.ProfileError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
