"""Deterministic source routing evaluation. No language model or network."""

import json

from backend.agents.hydro_chat import scenario_search
from backend.agents.knowledge import Knowledge

PROMPTS = {
    "short": [
        ("River rising fast", "FLOOD-01"),
        ("Suspected contamination", "WATER-01"),
        ("Pollution at outfall", "Wastewater quality"),
        ("OT cyber alarm", "ALARM-01"),
        ("camera feed missing", "INTAKE-02"),
        ("SAT-01", "SAT-01"),
        ("What is the alert escalation policy?", "ALERT-01"),
    ],
    "other_wording": [
        ("The river has been rising since dawn", "FLOOD-01"),
        ("Which case needs field verification?", "FLOOD-01"),
        ("People reported taste and odour complaints", "WATER-01"),
        ("Is the effluent BOD sample recent?", "Wastewater quality"),
        ("Two plant alarms arrived together", "ALARM-01"),
        ("Who checks the satellite water maps?", "SAT-01"),
        ("Why did the historian repeat a value?", "INTAKE-02"),
    ],
    "unsupported": [
        ("Tsunami at FLOOD-01", None),
        ("Is there a tsunami alert at the river gauge?", None),
        ("Tsunami warning for the SAT-01 flood", None),
        ("Tsunami or water contamination?", None),
    ],
}


def evaluate():
    library = Knowledge()
    result = {"revision": library.status()["revision"]}
    for name, pairs in PROMPTS.items():
        group = {"size": len(pairs), "bm25": 0, "routed": 0, "misses": []}
        for phrase, target in pairs:
            for variant, rows in [
                ("bm25", library.search(phrase)),
                ("routed", scenario_search(library, phrase)),
            ]:
                first = rows[0]["heading"].split(" > ")[-1] if rows else None
                if (target is None and first is None) or (
                    target and first and first.startswith(target)
                ):
                    group[variant] += 1
                else:
                    group["misses"].append(
                        {"route": variant, "query": phrase, "returned": first}
                    )
        result[name] = group
    return result


if __name__ == "__main__":
    print(json.dumps(evaluate(), sort_keys=True, indent=2))
