"""Mock workers that can be wrong. They are scripted shortcuts, not models.

When a packet has competing FACT lines, the plain mock always says UNKNOWN, so
every arm gives the same answer. These readers take one of five shortcuts
instead. No reader sees an answer key. Which tasks they fail is a consequence of
the shortcuts and the corpus written for this harness, so a score from them says
nothing about how often a real model fails.

``mixed``: each blind worker draws its own shortcut, so mistakes can differ.
``shared``: every worker in a run draws the same shortcut, so mistakes repeat.
"""
from __future__ import annotations

import hashlib
from typing import Any, Callable

from eval.swarm.provider import MockProvider

Fact = dict[str, str]


def _dates(packet: dict[str, Any]) -> dict[str, str]:
    found = {}
    for passage in packet["passages"]:
        for line in passage["text"].splitlines():
            if line.startswith("DATE:"):
                found[passage["source_id"]] = line[len("DATE:"):].strip()
    return found


def _careful(packet: dict[str, Any], group: list[Fact]) -> Fact | None:
    del packet, group
    return None


def _first(packet: dict[str, Any], group: list[Fact]) -> Fact | None:
    del packet
    return group[0]


def _last(packet: dict[str, Any], group: list[Fact]) -> Fact | None:
    del packet
    return group[-1]


def _newest(packet: dict[str, Any], group: list[Fact]) -> Fact | None:
    dates = _dates(packet)
    return max(group, key=lambda fact: dates.get(fact["source_id"], ""))


def _most_repeated(packet: dict[str, Any], group: list[Fact]) -> Fact | None:
    del packet
    counts: dict[str, int] = {}
    for fact in group:
        counts[fact["proposition"]] = counts.get(fact["proposition"], 0) + 1
    return max(group, key=lambda fact: counts[fact["proposition"]])


READERS: dict[str, Callable[[dict[str, Any], list[Fact]], Fact | None]] = {
    "careful": _careful,
    "first": _first,
    "last": _last,
    "newest": _newest,
    "most_repeated": _most_repeated,
}
MODES = ("mixed", "shared")


class MockReaderProvider(MockProvider):
    name = "mock-readers"

    def __init__(self, mode: str, run_seed: int, reader: str | None = None) -> None:
        if mode not in MODES:
            raise ValueError("mode must be one of " + ", ".join(MODES))
        if reader is not None and reader not in READERS:
            raise ValueError("unknown reader " + reader)
        self.mode = mode
        self.run_seed = run_seed
        self.reader = reader

    def reader_name(self, packet_id: str, seed: int) -> str:
        if self.reader is not None:
            return self.reader
        source = self.run_seed if self.mode == "shared" else seed
        digest = hashlib.sha256(f"{source}\n{packet_id}".encode("utf-8")).digest()
        names = sorted(READERS)
        return names[int.from_bytes(digest[:8], "big") % len(names)]

    def resolve(self, packet: dict[str, Any], group: list[Fact], seed: int) -> Fact | None:
        """Pick one of several competing FACT lines, or None for UNKNOWN."""
        return READERS[self.reader_name(packet["packet_id"], seed)](packet, group)
