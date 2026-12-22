"""Three memory tiers with fixed budgets. Agents read them and add notes through these typed calls only.

core: the case facts, plan, hold and open cards. Always in the prompt, never cut.
recall: earlier runs and human decisions on this case. Paged in, newest first.
archival: scenario sections from Qdrant and recorded handoffs. Paged in by search.
There is no call that writes a hold or a decision.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from .cache import ToolCache
from .contracts import checked
from .knowledge import Knowledge, KnowledgeUnavailable
from .run_contracts import AgentNote, ArchiveQuery, Passage, RecallQuery, TierUse
from .store import Item, RecordLog

BUDGETS = {"core": 6000, "recall": 800, "archival": 2400}  # Characters, about four to a token.


def _page(tier: str, items: Sequence[tuple[str, object]]) -> tuple[list, dict]:
    """Keep whole items in order until the budget is used."""
    kept, used = [], 0
    for text, item in items:
        if used + len(text) > BUDGETS[tier]:
            break
        kept.append(item)
        used += len(text)
    return kept, checked(TierUse, {"tier": tier, "chars": used, "budget": BUDGETS[tier], "items": len(kept),
                                   "left_out": len(items) - len(kept)})


class CaseMemory:
    def __init__(self, store: RecordLog, knowledge: Knowledge, scope: str, cache: ToolCache | None = None) -> None:
        self._store, self._knowledge, self._scope, self._cache = store, knowledge, scope, cache or ToolCache()

    def _bodies(self, kind: str, case_id: str) -> list[dict]:
        rows = (json.loads(row.body) for row in self._store.rows(kind, self._scope))
        return [body for body in rows if body["case_id"] == case_id][::-1]

    def core(self, case_id: str, facts: dict, plan: dict, hold: bool) -> tuple[dict, dict] | None:
        """Return what is always in the prompt beside the facts, or None when the case is too large for it."""
        decided = {row["review_id"] for row in self._bodies("receipt", case_id)}
        seen = {row["card_id"] for row in self._bodies("acknowledgement", case_id)}
        cards = [card for card in self._bodies("card", case_id) if card["id"] not in seen and card["review_id"] not in decided]
        block = {"on_hold": hold, "effort": plan["effort"], "open_concerns": sum(card["kind"] == "CHALLENGER_CONCERN" for card in cards)}
        kept, use = _page("core", [(json.dumps([facts, block]), block)])
        return (block, use) if kept else None

    def recall(self, query: dict) -> tuple[list[str], dict]:
        """Earlier decisions and notes on this case. Typed names are left out."""
        query = {"limit": 3, **checked(RecallQuery, query)}
        lines = [f"{row['recorded_at_utc'][:10]}: a person chose {row['decision']} for {row['action']}. "
                 f"The case was {'on hold' if row['hold'] else 'not on hold'}."
                 for row in self._bodies("receipt", query["case_id"])[:query["limit"]]]
        lines += [f"Earlier note from the {row['agent']} step: {row['text']}"
                  for row in self._bodies("note", query["case_id"])[:query["limit"]]]
        return _page("recall", [(line, line) for line in lines])

    def archive(self, query: dict) -> tuple[dict[str, dict], dict]:
        """Search the scenarios. Each section gets an ID (K1, K2) that a claim can cite."""
        query = {"limit": 2, **checked(ArchiveQuery, query)}
        try:
            found = self._cache.remember("scenarios", json.dumps([query["text"], query["limit"]]),
                                         lambda: self._knowledge.search(query["text"], query["limit"]))
        except KnowledgeUnavailable:
            found = []
        items = [checked(Passage, {name: item[name] for name in ("source", "heading", "text")}) for item in found]
        kept, use = _page("archival", [(item["heading"] + item["text"], item) for item in items])
        return {f"K{number}": item for number, item in enumerate(kept, 1)}, use

    def keep(self, found: list[dict]) -> tuple[dict[str, dict], dict]:
        """Give the sections that the research team chose an ID each, inside the budget of this tier."""
        items = [checked(Passage, item) for item in found]
        kept, use = _page("archival", [(item["heading"] + item["text"], item) for item in items])
        return {f"K{number}": item for number, item in enumerate(kept, 1)}, use

    def background(self, query: dict) -> list[dict]:
        """Search the UN background pages, for context only."""
        query = {"limit": 1, **checked(ArchiveQuery, query)}
        try:
            found = self._cache.remember("scenarios", json.dumps(["background", query["text"], query["limit"]]),
                                         lambda: self._knowledge.search(query["text"], query["limit"], "background"))
        except KnowledgeUnavailable:
            return []
        return [checked(Passage, {name: item[name] for name in ("source", "heading", "text")}) for item in found]

    def note(self, note: dict) -> None:
        note = checked(AgentNote, note)
        self._store.append(self._scope, Item("note", f"{note['trace_id']}:{note['agent']}", note))
