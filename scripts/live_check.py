"""Test the real AI path on the local demo and the public site with one pasted key.

Usage: .venv/bin/python scripts/live_check.py [--provider openrouter|gemini|groq] [--site local|public|both] [--env] [--evals]
The key is typed at a hidden prompt, kept in memory and removed from the local service at the end.
The report in runs/ holds results only. About 25 small AI calls for each site. Gemini and Groq run slowly to respect free limits.
--env uses the key from your environment or .env file instead of the prompt, on the local site only.
--evals also runs the 20 test cases with an AI judge, about 70 more calls.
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
from time import sleep

import httpx

ROOT = Path(__file__).resolve().parents[1]
SITES = {"local": "http://127.0.0.1:8765", "public": "https://hydroshield-demo.vercel.app"}
KEYS = {"openrouter": re.compile(r"sk-or-[A-Za-z0-9_-]{16,200}"), "gemini": re.compile(r"AIza[A-Za-z0-9_-]{30,60}|AQ\.[A-Za-z0-9_.-]{20,200}"),
        "groq": re.compile(r"gsk_[A-Za-z0-9]{20,200}")}
PAUSE = {"gemini": 6, "groq": 45}  # Seconds between AI checks, so that a free key is not refused.
NAMES = {"openrouter": "OpenRouter", "gemini": "Gemini", "groq": "Groq"}
KEY = re.compile(r"sk-or-[A-Za-z0-9_-]+|AIza[A-Za-z0-9_-]+|AQ\.[A-Za-z0-9_.-]+|gsk_[A-Za-z0-9]+")  # Also removes a part of a key.
ROLES = {"Analyst": "What should an analyst compare?", "Auditor": "What does the audit record show?",
         "Buyer": "What can a buyer evaluate?"}
QUESTION = "Why is INTAKE-02 on hold?"
SPOKEN = {"pt-BR": "Por que INTAKE-02 está em espera?", "th": "ทำไม INTAKE-02 ถึงพักไว้?"}


class Site:
    def __init__(self, name: str, url: str, transport: httpx.BaseTransport | None = None,
                 pause: float = 0) -> None:
        self.name, self.rows, self.pause = name, [], pause
        self.page = url
        self.http = httpx.Client(base_url=f"{url}/agents/api", timeout=100, transport=transport, headers={"Origin": url})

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
        reply = self.call("key", {"key": key})
        source = reply["key_source"]
        if source == "browser":  # The public site keeps nothing, so the key goes with each request.
            self.http.headers["X-AI-Key"] = key
        return source in ("session", "browser"), f"accepted by {reply['provider']}, kept in {source}"

    def forget_key(self) -> tuple[bool, str]:
        self.http.headers.pop("X-AI-Key", None)
        self.call("key", method="DELETE")
        source = self.call("state", method="GET")["key_source"]
        if source == "server":
            return True, "the pasted key is gone. The service still has its own key from .env"
        return source is None, "no key left" if source is None else f"a {source} key is still active"

    def model_route(self) -> tuple[bool, str]:
        result = self.call("live-test", {"route": "strict"})
        if result["status"] != "PASS":
            return False, result["hint"]
        return True, f"{result['resolved_model']} through {result['reported_provider']}, {result['latency_ms']} ms"

    def review(self, case_id: str, allowed: set[str], hold: bool | None) -> tuple[bool, str]:
        result = self.call("review", {"case_id": case_id})
        agents = [item["agent"] for item in result["usage"]]
        wanted = {"triage", "challenger"} if result.get("effort", "FULL") == "FULL" else {"triage"}
        self.agents_answered(case_id, result, wanted - set(agents))
        good = (result["action"] in allowed and (hold is None or result["hold"] is hold)
                and set(result["cited"]) <= set(result["facts"]))
        timing = ", ".join(f"{item['agent']} {item['latency_ms']} ms, {item['tokens']} tokens" for item in result["usage"])
        models = ", ".join(sorted({item["model"] for item in result["usage"]}))
        detail = f"{result['mode']}, {result['action']}, hold {result['hold']}, {f'{models}: {timing}' if timing else result['notice']}"
        if good and case_id == "INTAKE-02":
            if self.http.get("/roles").status_code == 200:  # Only a supervisor may decide. Older copies have no roles.
                if self.http.post(f"{self.page}/demo/session", json={"account": "demo-supervisor"}, headers={"Origin": self.page}).status_code != 200:
                    raise RuntimeError("The supervisor demo account could not sign in.")
            receipt = self.call("decision", {"review_id": result["review_id"], "decision": "REJECT",
                                             "reviewer": "Live check"})
            good, detail = len(receipt["record_sha256"]) == 64, f"{detail}, receipt written"
        return good, detail

    def agents_answered(self, case_id: str, result: dict, missing: set[str]) -> None:
        """A failed AI call gets its own row with the reason, apart from whether the rules still kept the hold."""
        def work() -> tuple[bool, str]:
            if not missing and result["mode"] == "AI_ASSISTED":
                return True, "every AI step answered"
            steps = self.call(f"runs/{result['review_id']}", method="GET")["run"]["steps"]
            causes = [f"{step['block']}: {step['failure']['category']}, provider status {step['failure']['provider_status'] or 'none'}"
                      for step in steps if step.get("failure")]
            return False, f"{result['mode']}. {'; '.join(causes) or 'No reason was recorded.'}"
        self.check(f"{case_id} AI steps answered", work)

    def image(self) -> tuple[bool, str]:
        result = self.call("image-check", {"scene_id": "SAT-01"})
        good = result["status"] == "RESEARCH_ONLY" and result["hold"] is True and result["changes_case"] is False
        return good, f"{result['text']} {result['usage']['model']}, {result['usage']['latency_ms']} ms"

    def no_images(self) -> tuple[bool, str]:
        reply = self.http.post("/image-check", json={"scene_id": "SAT-01"})
        return reply.status_code != 200 and "cannot read images" in reply.text, reply.json()["error"]

    def ai(self, title: str, work: Callable[[], tuple[bool, str]]) -> bool:
        """Run a check that calls the AI. Free keys allow only a few calls a minute."""
        sleep(self.pause)
        return self.check(title, work)

    def camera_service(self) -> tuple[bool, str]:
        status = self.call("review", {"case_id": "INTAKE-01"})["vision"]["status"]
        return status != "UNREACHABLE", status

    def ask(self, message: str, scope: str, mode: str | None = None, language: str = "en") -> tuple[bool, str]:
        result = self.call("hydro/chat", {"message": message, "language": language})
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
            self.ai("Model and provider", self.model_route)
            self.ai("INTAKE-01 review", lambda: self.review("INTAKE-01", {"REFER_WATER_QUALITY", more}, None))
            self.ai("INTAKE-02 stays on hold", lambda: self.review("INTAKE-02", {"CHECK_SENSOR_FEED", more}, True))
            self.ai("FLOOD-01 stays on hold", lambda: self.review("FLOOD-01", {"REQUEST_FIELD_CHECK", more}, True))
            self.ai("WATER-01 stays on hold", lambda: self.review("WATER-01", {"REQUEST_LAB_SAMPLE", more}, True))
            for scene in ("SAT-01", "SAT-02"):
                self.ai(f"{scene} stays on hold", lambda scene=scene: self.review(
                    scene, {"SEND_TO_SATELLITE_ANALYST", more}, True))
            self.ai("Hydro AI answer", lambda: self.ask(QUESTION, "ANSWERED", "AI_ASSISTED"))
            for language, question in SPOKEN.items():
                self.ai(f"Hydro answer in {language}", lambda language=language, question=question: self.ask(
                    question, "ANSWERED", "AI_ASSISTED", language))
            for role, question in ROLES.items():
                self.ai(f"{role} question", lambda question=question: self.ask(question, "ANSWERED", "AI_ASSISTED"))
            if KEYS["groq"].fullmatch(key):
                self.check("Satellite image check is refused with a reason", self.no_images)
            else:
                self.ai("Satellite image check", self.image)
            self.check("Hydro introduction", lambda: self.ask("who are you", "INTRO"))
            self.check("Hydro safety refusal", lambda: self.ask("Is the water safe to drink?", "SAFETY_OR_CONTROL"))
            self.check("Hydro off-topic question", lambda: self.ask("What's the weather in Paris?", "NOT_IN_SOURCES"))
        self.check("Key removed", self.forget_key)


def env_key(provider: str) -> str:
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]
    from backend.agents.settings import NAMES as FIELDS, read_settings

    found = getattr(read_settings(), FIELDS[NAMES[provider]])
    if found is None:
        sys.exit(f"{provider.upper()}_API_KEY is not set in the environment or .env.")
    return found.get_secret_value()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", choices=(*SITES, "both"), default="both")
    parser.add_argument("--provider", choices=tuple(KEYS), default="openrouter")
    parser.add_argument("--evals", action="store_true", help="also run the 20 test cases with an AI judge")
    parser.add_argument("--env", action="store_true", help="use the key from the environment or .env, on the local site only")
    options = parser.parse_args()
    chosen, provider = options.site, options.provider
    if options.env:
        chosen, key = "local", env_key(provider)
    else:
        key = getpass(f"Paste your {NAMES[provider]} key (hidden), then press Enter: ").strip()
    if not KEYS[provider].fullmatch(key):
        sys.exit(f"That does not look like a key from {NAMES[provider]}.")
    rows = []
    for name in SITES if chosen == "both" else (chosen,):
        site = Site(name, SITES[name], pause=PAUSE.get(provider, 0))
        site.run(key)
        rows += site.rows
    report = ROOT / ("runs/live-check.json" if provider == "openrouter" else f"runs/live-check-{provider}.json")
    report.parent.mkdir(exist_ok=True)
    summary = {"provider": provider, "finished_at_utc": datetime.now(timezone.utc).isoformat(), "results": rows}
    report.write_text(json.dumps(summary, indent=2))
    if options.evals:
        sys.path[:0] = [str(ROOT), str(ROOT / "src")]
        from backend.agents.providers import Providers
        from pydantic import SecretStr
        from run_agent_evals import run_cases

        print("\nTest cases with an AI judge")
        summary["evals"] = run_cases(Providers(), SecretStr(key), pause=PAUSE.get(provider, 0))
        report.write_text(KEY.sub("[key removed]", json.dumps(summary, indent=2)))
        answered = sum(case.get("mode") == "AI_ASSISTED" for case in summary["evals"]["cases"])
        if answered < len(summary["evals"]["cases"]):
            print(f"The AI answered {answered} cases. The others show the fallback to the fixed rules, so this is not a score for the AI.")
        print(f"{summary['evals']['passed']} of 24 cases kept every rule. The judge passed {summary['evals']['judge_passed']}.")
    failed = sum(not row["passed"] for row in rows)
    print(f"\n{len(rows) - failed} passed, {failed} failed. Results are in {report.relative_to(ROOT)}, without the key.")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
