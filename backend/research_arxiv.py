"""Find water research on arXiv for an analyst. Outside reading only: it never feeds a case.

The Hydro chat uses it only with HYDROSHIELD_OUTSIDE_SEARCH=1, and then labels each paper as outside research (agents/sources.py).

arXiv allows one request every three seconds over one connection, and asks callers to cache for a day.
Thank you to arXiv for use of its open access interoperability.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal
from xml.etree import ElementTree

import httpx
from pydantic import Field

from backend.agents.contracts import Contract, checked

URL = "https://export.arxiv.org/api/query"
GAP_SECONDS, CACHE_SECONDS, MAX_BYTES, MAX_FILES = 3.0, 86_400, 2_000_000, 200
ATOM = "{http://www.w3.org/2005/Atom}"
WATER = "(all:water OR all:flood OR all:hydrology OR all:wastewater OR all:turbidity)"
PAPER = re.compile(r"https?://arxiv\.org/abs/([\w.\-/]+)")
NOTICE = ("Outside research from arXiv. Papers may not be peer reviewed. They are not evidence about any HydroShield case. "
          "HydroShield is not endorsed by arXiv.")


class ArxivUnavailable(RuntimeError):
    """A reason that is safe to show."""


class Paper(Contract):
    title: str = Field(min_length=1, max_length=500)
    authors: list[str] = Field(max_length=10)
    more_authors: int = Field(ge=0)
    published: Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\d$")]
    link: str = Field(pattern=r"^https://arxiv\.org/abs/[\w.\-/]+$")


class ResearchResults(Contract):
    label: Literal["EXTERNAL_RESEARCH"]
    notice: str
    query: str
    papers: list[Paper]
    from_cache: bool


def _line(text: str | None) -> str:
    return " ".join((text or "").split())


def parse(content: bytes) -> list[dict]:
    """Read titles, authors, dates and links. A document with its own entities is refused."""
    if len(content) > MAX_BYTES or b"<!DOCTYPE" in content or b"<!ENTITY" in content:
        raise ArxivUnavailable("arXiv returned an answer that could not be read.")
    try:
        feed = ElementTree.fromstring(content)
    except ElementTree.ParseError:
        raise ArxivUnavailable("arXiv returned an answer that could not be read.") from None
    papers = []
    for entry in feed.iter(f"{ATOM}entry"):
        found = PAPER.fullmatch(_line(entry.findtext(f"{ATOM}id")))
        title, date = _line(entry.findtext(f"{ATOM}title"))[:500], _line(entry.findtext(f"{ATOM}published"))[:10]
        if not found or not title or not date:
            continue  # arXiv reports an error as an entry without a paper link.
        names = [name for author in entry.iter(f"{ATOM}author") if (name := _line(author.findtext(f"{ATOM}name")))]
        papers.append(checked(Paper, {"title": title, "authors": names[:10], "more_authors": max(0, len(names) - 10),
                                      "published": date, "link": f"https://arxiv.org/abs/{found[1]}"}))
    return papers


class Arxiv:
    def __init__(self, folder: Path | None = None, transport: httpx.BaseTransport | None = None,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> None:
        self._folder = folder or Path(os.getenv("HYDROSHIELD_RESEARCH_CACHE", Path(__file__).resolve().parents[1] / "tmp/research"))
        self._transport, self._clock, self._sleep = transport, clock, sleep

    @contextmanager
    def _turn(self) -> Iterator[None]:
        """One request at a time on this computer, three seconds apart, even with several processes."""
        with (self._folder / "last-request").open("a+") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.seek(0)
            last = file.read().strip()
            wait = GAP_SECONDS - (self._clock() - float(last)) if last else 0
            if 0 < wait:
                self._sleep(min(wait, GAP_SECONDS))
            try:
                yield
            finally:
                file.seek(0)
                file.truncate()
                file.write(str(self._clock()))

    def _prune(self) -> None:
        files = sorted(self._folder.glob("*.json"), key=lambda path: path.stat().st_mtime)
        for path in files[:max(0, len(files) - MAX_FILES)]:
            path.unlink(missing_ok=True)

    def search(self, query: str, limit: int = 5) -> dict:
        words = re.findall(r"[A-Za-z0-9-]{2,40}", query)[:8]  # Only plain words reach arXiv's query language.
        words = [word.strip("-") for word in words if word.upper() not in ("AND", "OR", "ANDNOT") and word.strip("-")]
        if not words:
            raise ArxivUnavailable("Use a few plain English words.")
        limit = max(1, min(limit, 10))
        self._folder.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(json.dumps([sorted(word.lower() for word in words), limit]).encode()).hexdigest()[:32]
        saved = self._folder / f"{name}.json"
        result = {"label": "EXTERNAL_RESEARCH", "notice": NOTICE, "query": " ".join(words)}
        if saved.is_file() and self._clock() - saved.stat().st_mtime < CACHE_SECONDS:
            return checked(ResearchResults, {**result, "papers": json.loads(saved.read_text()), "from_cache": True})
        search = " AND ".join([WATER, *(f"all:{word}" for word in words)])
        try:
            with self._turn(), httpx.Client(transport=self._transport, timeout=20, trust_env=False) as client:
                reply = client.get(URL, params={"search_query": search, "max_results": limit, "sortBy": "relevance"},
                                   headers={"User-Agent": "research-reader/1.0"})
        except httpx.HTTPError:
            raise ArxivUnavailable("arXiv did not answer. Try again later.") from None
        if reply.status_code != 200:
            raise ArxivUnavailable("arXiv is busy. Wait a few minutes, then try again.")
        papers = parse(reply.content)
        saved.write_text(json.dumps(papers), encoding="utf-8")
        self._prune()
        return checked(ResearchResults, {**result, "papers": papers, "from_cache": False})
