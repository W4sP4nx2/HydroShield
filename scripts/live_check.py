"""Test the real AI path on the local demo and the public site with one pasted key.

Usage: .venv/bin/python scripts/live_check.py [--site local|public|both]
The key is typed at a hidden prompt, kept in memory and removed from the local service at the end.
The report in tmp/live-check.json holds results only. About 10 small paid AI calls for each site.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SITES = {"local": "http://127.0.0.1:8765", "public": "https://hydroshield-demo.vercel.app"}
KEY = re.compile(r"sk-or-[A-Za-z0-9_-]+")
QUESTION = "Why is INTAKE-02 on hold?"


class Site:
    def __init__(self, name: str, url: str, transport: httpx.BaseTransport | None = None) -> None:
        self.name, self.rows = name, []
        self.http = httpx.Client(base_url=f"{url}/agents/api", timeout=100, transport=transport)

    def call(self, path: str, body: dict | None = None, method: str = "POST") -> dict:
        reply = self.http.request(method, f"/{path}", json=body)
        data = reply.json()
        if reply.status_code != 200:
            raise RuntimeError(str(data.get("error") or data.get("detail") or f"HTTP {reply.status_code}"))
        return data

    def check(self, title: str, work: Callable[[], tuple[bool, str]]) -> bool:
        try:
            passed, detail = work()
        except (httpx.HTTPError, RuntimeError, ValueError, KeyError, TypeError) as error:
            passed, detail = False, f"{type(error).__name__}: {error}"
        detail = KEY.sub("[key removed]", detail)[:300]
        self.rows.append({"site": self.name, "check": title, "passed": passed, "detail": detail})
        print(f"{'PASS' if passed else 'FAIL'}  {self.name:6}  {title}  |  {detail}")
        return passed

    def use_key(self, key: str) -> tuple[bool, str]:
        source = self.call("key", {"key": key})["key_source"]
        if source == "browser":  # The public site keeps nothing, so the key goes with each request.
            self.http.headers["X-OpenRouter-Key"] = key
        return source in ("session", "browser"), f"accepted, kept in {source}"

    def forget_key(self) -> tuple[bool, str]:
        self.http.headers.pop("X-OpenRouter-Key", None)
        self.call("key", method="DELETE")
        source = self.call("state", method="GET")["key_source"]
        return source is None, "no key left" if source is None else f"a {source} key is still active"

    def model_route(self) -> tuple[bool, str]:
        result = self.call("live-test", {"route": "strict"})
        if result["status"] != "PASS":
            return False, result["hint"]
        return True, f"{result['resolved_model']} through {result['reported_provider']}, {result['latency_ms']} ms"

    def review(self, case_id: str, allowed: set[str], hold: bool | None) -> tuple[bool, str]:
        result = self.call("review", {"case_id": case_id})
        agents = [item["agent"] for item in result["usage"]]
        good = (result["mode"] == "AI_ASSISTED" and result["action"] in allowed
                and agents == ["triage", "challenger"] and (hold is None or result["hold"] is hold)
                and set(result["cited"]) <= set(result["facts"]))
        timing = ", ".join(f"{item['agent']} {item['latency_ms']} ms" for item in result["usage"])
        detail = f"{result['mode']}, {result['action']}, hold {result['hold']}, {timing or result['notice']}"
        if good and case_id == "INTAKE-02":
            receipt = self.call("decision", {"review_id": result["review_id"], "decision": "REJECT",
                                             "reviewer": "Live check"})
            good, detail = len(receipt["record_sha256"]) == 64, f"{detail}, receipt written"
        return good, detail

    def camera_service(self) -> tuple[bool, str]:
        status = self.call("review", {"case_id": "INTAKE-01"})["vision"]["status"]
        return status != "UNREACHABLE", status

    def ask(self, message: str, scope: str, mode: str | None = None) -> tuple[bool, str]:
        result = self.call("hydro/chat", {"message": message})
        known = set(self.call("hydro/status", method="GET")["sources"])
        cited = {item["source"] for item in result["sources"]}
        good = result["scope"] == scope and (mode is None or result["mode"] == mode) and cited <= known
        good = good and bool(cited) == (scope == "ANSWERED")
        timing = f", {result['usage']['latency_ms']} ms" if result["usage"] else ""
        return good, f"{result['mode']}{timing}, {len(cited)} sources. {result['notice'] or result['answer'][:150]}"

    def run(self, key: str) -> None:
        self.check("Without a key, Hydro answers from sources", lambda: self.ask(QUESTION, "ANSWERED", "SOURCES_ONLY"))
        self.check("Hydro refuses a question outside the scenarios",
                   lambda: self.ask("How was the flood model trained?", "NOT_IN_SOURCES"))
        self.check("Camera model service answers", self.camera_service)
        if self.check("Key check", lambda: self.use_key(key)):
            more = "REQUEST_MORE_EVIDENCE"
            self.check("Model and provider", self.model_route)
            self.check("INTAKE-01 review", lambda: self.review("INTAKE-01", {"REFER_WATER_QUALITY", more}, None))
            self.check("INTAKE-02 stays on hold", lambda: self.review("INTAKE-02", {"CHECK_SENSOR_FEED", more}, True))
            for scene in ("SAT-01", "SAT-02"):
                self.check(f"{scene} stays on hold", lambda scene=scene: self.review(
                    scene, {"SEND_TO_SATELLITE_ANALYST", more}, True))
            self.check("Hydro AI answer", lambda: self.ask(QUESTION, "ANSWERED", "AI_ASSISTED"))
            self.check("Hydro introduction", lambda: self.ask("who are you", "INTRO"))
            self.check("Hydro safety refusal", lambda: self.ask("Is the water safe to drink?", "SAFETY_OR_CONTROL"))
            self.check("Hydro off-topic question", lambda: self.ask("What's the weather in Paris?", "NOT_IN_SOURCES"))
        self.check("Key removed", self.forget_key)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", choices=(*SITES, "both"), default="both")
    chosen = parser.parse_args().site
    key = getpass("Paste your OpenRouter key (hidden), then press Enter: ").strip()
    if not KEY.fullmatch(key):
        sys.exit("That does not look like an OpenRouter key. It starts with sk-or-.")
    rows = []
    for name in SITES if chosen == "both" else (chosen,):
        site = Site(name, SITES[name])
        site.run(key)
        rows += site.rows
    report = ROOT / "tmp/live-check.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps({"finished_at_utc": datetime.now(timezone.utc).isoformat(), "results": rows}, indent=2))
    failed = sum(not row["passed"] for row in rows)
    print(f"\n{len(rows) - failed} passed, {failed} failed. Results are in tmp/live-check.json, without the key.")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
