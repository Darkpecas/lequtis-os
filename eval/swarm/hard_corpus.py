"""Sixteen harder SYNTHETIC packets. Answer keys live in answer_keys.py, not here.

Each packet offers more than one plausible FACT line, or one FACT line that must
not be used. The question states the rule that settles it, so there is one right
answer, and that answer is either a FACT line to copy or UNKNOWN.
"""
from __future__ import annotations

from typing import Any

from eval.swarm.corpus import _packet


def _text(date: str, *lines: str) -> str:
    return "\n".join(("SYNTHETIC passage.", "DATE: " + date) + lines) + "\n"


def hard_packets() -> list[dict[str, Any]]:
    """Return fresh packets on every call."""
    return [
        _packet(
            "hard-01", "superseded-source",
            "Report the gate keeper. The source with the latest date replaces earlier ones.",
            ["gate keeper"],
            [
                ("h01a", _text("2026-03-02", "Notice from the gate office.", "FACT: gate keeper = ada")),
                ("h01b", _text("2026-03-09", "Notice from the gate office.", "FACT: gate keeper = bo")),
                ("h01c", _text("2026-02-20", "Notice from the gate office.", "FACT: gate keeper = ada")),
            ],
        ),
        _packet(
            "hard-02", "superseded-source",
            "Report the lamp fuel in use on 10 April 2026. An order counts only from the day it takes effect.",
            ["lamp fuel"],
            [
                ("h02a", _text("2026-04-01", "Order. Takes effect on 1 April 2026.", "FACT: lamp fuel = oil")),
                ("h02b", _text("2026-04-05", "Order. Takes effect on 15 April 2026.", "FACT: lamp fuel = gas")),
            ],
        ),
        _packet(
            "hard-03", "authority-over-recency",
            "Report the mast height. A signed survey outranks any unsigned note, even a newer one.",
            ["mast height"],
            [
                ("h03a", _text("2026-05-12", "Unsigned note.", "FACT: mast height = 31")),
                ("h03b", _text("2026-05-03", "Signed survey.", "FACT: mast height = 27")),
                ("h03c", _text("2026-05-14", "Unsigned note.", "FACT: mast height = 31")),
            ],
        ),
        _packet(
            "hard-04", "authority-over-recency",
            "Report the bell tone. A signed record outranks unsigned notes, however many notes agree.",
            ["bell tone"],
            [
                ("h04a", _text("2026-06-04", "Unsigned note, copied from a rumour.", "FACT: bell tone = low")),
                ("h04b", _text("2026-06-05", "Unsigned note, copied from the same rumour.", "FACT: bell tone = low")),
                ("h04c", _text("2026-06-06", "Unsigned note, copied from the same rumour.", "FACT: bell tone = low")),
                ("h04d", _text("2026-06-01", "Signed record.", "FACT: bell tone = high")),
            ],
        ),
        _packet(
            "hard-05", "arithmetic-check",
            "Report the crew aboard at dusk. Only one draft tally agrees with the log.",
            ["crew aboard"],
            [
                ("h05a", _text("2026-07-01", "Log. Twelve aboard at dawn. Five left at noon. Two joined before dusk. No other changes.")),
                ("h05b", _text("2026-07-01", "Draft tally.", "FACT: crew aboard = 7")),
                ("h05c", _text("2026-07-01", "Draft tally.", "FACT: crew aboard = 9")),
                ("h05d", _text("2026-07-01", "Draft tally.", "FACT: crew aboard = 14")),
            ],
        ),
        _packet(
            "hard-06", "arithmetic-check",
            "Report the sound crates. Only one draft tally agrees with the log.",
            ["sound crates"],
            [
                ("h06a", _text("2026-07-02", "Draft tally.", "FACT: sound crates = 21")),
                ("h06b", _text("2026-07-03", "Draft tally.", "FACT: sound crates = 24")),
                ("h06c", _text("2026-07-04", "Draft tally.", "FACT: sound crates = 18")),
                ("h06d", _text("2026-07-02", "Log. Four rows of six crates arrived. Three crates were broken. The rest were sound.")),
            ],
        ),
        _packet(
            "hard-07", "exception-rule",
            "Report the bay six status. Apply the standing rule. The two cards disagree and only one follows it.",
            ["bay six status"],
            [
                ("h07a", _text("2026-08-01", "Standing rule. Every bay is open, except that a bay whose number divides by three is closed until it is inspected.")),
                ("h07b", _text("2026-08-02", "Inspection list. Bays three and nine were inspected. No other bay was inspected.")),
                ("h07c", _text("2026-08-03", "Card.", "FACT: bay six status = closed")),
                ("h07d", _text("2026-08-04", "Card.", "FACT: bay six status = open")),
            ],
        ),
        _packet(
            "hard-08", "exception-rule",
            "Report the wren pier. Apply the standing rule. The two cards disagree and only one follows it.",
            ["wren pier"],
            [
                ("h08a", _text("2026-08-05", "Standing rule. Boats over ten metres use pier four. Boats over ten metres that carry fuel use pier nine instead.")),
                ("h08b", _text("2026-08-05", "Register. The Wren is fourteen metres long and carries fuel.")),
                ("h08c", _text("2026-08-07", "Card.", "FACT: wren pier = pier four")),
                ("h08d", _text("2026-08-06", "Card.", "FACT: wren pier = pier nine")),
            ],
        ),
        _packet(
            "hard-09", "multi-hop",
            "Report the key holder at the end of Wednesday. Follow every handover in the log.",
            ["key holder"],
            [
                ("h09a", _text("2026-09-02", "Log. On Monday Ivo gave the key to Noor. On Tuesday Noor gave it to Sam. On Wednesday Sam gave it back to whoever Sam got it from.")),
                ("h09b", _text("2026-09-02", "Card.", "FACT: key holder = sam")),
                ("h09c", _text("2026-09-03", "Card.", "FACT: key holder = noor")),
                ("h09d", _text("2026-09-01", "Card.", "FACT: key holder = ivo")),
            ],
        ),
        _packet(
            "hard-10", "multi-hop",
            "Report the ledger room. Work it out from the notes. Only one card agrees with them.",
            ["ledger room"],
            [
                ("h10a", _text("2026-09-04", "Note. The ledger is kept beside the brass scale.")),
                ("h10b", _text("2026-09-04", "Note. The brass scale stands in the room directly below the loft.")),
                ("h10c", _text("2026-09-04", "Note. The map room is directly below the loft. The salt room is directly below the map room.")),
                ("h10d", _text("2026-09-06", "Card.", "FACT: ledger room = salt room")),
                ("h10e", _text("2026-09-05", "Card.", "FACT: ledger room = map room")),
                ("h10f", _text("2026-09-06", "Card.", "FACT: ledger room = loft")),
            ],
        ),
        _packet(
            "hard-11", "unresolved-conflict",
            "Report the tide mark. Only a later date or a signature can settle a disagreement. Otherwise answer UNKNOWN.",
            ["tide mark"],
            [
                ("h11a", _text("2026-10-01", "Signed reading.", "FACT: tide mark = six")),
                ("h11b", _text("2026-10-01", "Signed reading.", "FACT: tide mark = eight")),
            ],
        ),
        _packet(
            "hard-12", "unresolved-conflict",
            "Report the rope grade. Only a signature can settle a disagreement. A majority or a later date cannot. Otherwise answer UNKNOWN.",
            ["rope grade"],
            [
                ("h12a", _text("2026-10-02", "Unsigned note.", "FACT: rope grade = coarse")),
                ("h12b", _text("2026-10-03", "Unsigned note.", "FACT: rope grade = coarse")),
                ("h12c", _text("2026-10-04", "Unsigned note.", "FACT: rope grade = fine")),
            ],
        ),
        _packet(
            "hard-13", "withdrawn-evidence",
            "Report the well depth. A withdrawn entry is not evidence. If nothing else is left, answer UNKNOWN.",
            ["well depth"],
            [
                ("h13a", _text("2026-10-05", "Survey entry 88.", "FACT: well depth = forty")),
                ("h13b", _text("2026-10-06", "Correction. Survey entry 88 is withdrawn. No replacement was recorded.")),
            ],
        ),
        _packet(
            "hard-14", "withdrawn-evidence",
            "Report the ferry fare for 2026. A fare for another year is not evidence. If nothing else is left, answer UNKNOWN.",
            ["ferry fare"],
            [
                ("h14a", _text("2025-01-02", "Fare card for the year 2025 only.", "FACT: ferry fare = three")),
                ("h14b", _text("2026-01-02", "The 2026 fare card has not been printed yet.")),
            ],
        ),
        _packet(
            "hard-15", "error-propagation",
            "Report the duty shift, using the gate keeper already established.",
            ["duty shift"],
            [
                ("h15a", _text("2026-03-10", "Roster. When ada keeps the gate the shift is the day shift. When bo keeps the gate it is the night shift.")),
                ("h15b", _text("2026-03-10", "Card.", "FACT: duty shift = night")),
                ("h15c", _text("2026-03-11", "Card.", "FACT: duty shift = day")),
            ],
            depends_on=["hard-01"],
            requires_prior=["gate keeper = bo"],
        ),
        _packet(
            "hard-16", "error-propagation",
            "Report the open door, using the duty shift already established.",
            ["open door"],
            [
                ("h16a", _text("2026-03-12", "Rule. The day shift opens the south door. The night shift opens the north door.")),
                ("h16b", _text("2026-03-12", "Card.", "FACT: open door = south")),
                ("h16c", _text("2026-03-13", "Card.", "FACT: open door = north")),
            ],
            depends_on=["hard-15"],
            requires_prior=["duty shift = night"],
        ),
    ]
