"""Held-out grader keys. Workers are not given this module.

This is a code-level holdout: the worker function does not receive these
records. It is not an operating-system access boundary.
"""
from __future__ import annotations

from typing import Any


def keys() -> dict[str, dict[str, Any]]:
    return {
        "syn-01": {
            "unknown": False,
            "acceptable_propositions": ["beacon color = amber", "dock count = 4"],
        },
        "syn-02": {
            "unknown": False,
            "acceptable_propositions": ["beacon = north"],
        },
        "syn-03": {
            "unknown": False,
            "acceptable_propositions": ["route = follow the north beacon"],
        },
        "syn-04": {
            "unknown": False,
            "acceptable_propositions": ["eta = two days"],
        },
        "syn-05": {"unknown": True, "acceptable_propositions": []},
        "syn-06": {"unknown": True, "acceptable_propositions": []},
        "syn-07": {
            "unknown": False,
            "acceptable_propositions": ["motto = hold fast"],
        },
        "syn-08": {
            "unknown": False,
            "acceptable_propositions": ["signal = steady"],
        },
    }


def hard_keys() -> dict[str, dict[str, Any]]:
    """Keys for hard_corpus.py. None means the right answer is UNKNOWN."""
    gold = {
        "hard-01": "gate keeper = bo",
        "hard-02": "lamp fuel = oil",
        "hard-03": "mast height = 27",
        "hard-04": "bell tone = high",
        "hard-05": "crew aboard = 9",
        "hard-06": "sound crates = 21",
        "hard-07": "bay six status = closed",
        "hard-08": "wren pier = pier nine",
        "hard-09": "key holder = noor",
        "hard-10": "ledger room = map room",
        "hard-11": None,
        "hard-12": None,
        "hard-13": None,
        "hard-14": None,
        "hard-15": "duty shift = night",
        "hard-16": "open door = north",
    }
    return {
        packet_id: {
            "unknown": proposition is None,
            "acceptable_propositions": [] if proposition is None else [proposition],
        }
        for packet_id, proposition in gold.items()
    }
