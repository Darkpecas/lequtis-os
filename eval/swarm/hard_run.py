#!/usr/bin/env python3
"""Run the same four arms on the sixteen harder packets and report score and cost.

``--provider mock`` uses scripted shortcut readers. Its scores are MOCK and say
nothing about real models. ``--provider local`` uses the free open-weights model
already supported by this harness, with money_cap 0. Hosted providers stay
refused.
"""
from __future__ import annotations

import argparse
import json
import statistics
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from eval.swarm.arms import ARMS, run_arm
from eval.swarm.budget import CAP, LOCAL_CAP, LOCAL_COST
from eval.swarm.hard_corpus import hard_packets
from eval.swarm.local_run import _usage
from eval.swarm.metrics import correctness_adjusted_latency
from eval.swarm.mock_readers import MODES, MockReaderProvider
from eval.swarm.provider import load_provider
from eval.swarm.runner import _digest, _falsifiers

ARM_NAMES = {
    "A": "one worker",
    "B": "three blind workers, must all agree",
    "C": "scheduled parallel workers",
    "D": "self-assigning workers",
}
# Preregistered in eval/swarm/PREREGISTRATION.md before the evidence run.
MARGIN = 0.10
CEILING = 0.90
FLOOR = 0.10
LOCAL_TEMPERATURE = 0.7
MOCK_NOTE = (
    "MOCK RESULT. The workers are scripted shortcuts, not AI models. "
    "These scores check the test itself. They do not show whether a swarm helps."
)
LOCAL_NOTE = (
    "REAL SMALL-MODEL RESULT. One small free model on made-up tasks with an "
    "automatic mark. It is not evidence about large models."
)


def summarise(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Average one arm over its repeats."""
    metrics = [run["metrics"] for run in runs]
    total = metrics[0]["tasks_total"]
    right = [item["tasks_right"] for item in metrics]

    def mean(key: str) -> float:
        return round(statistics.fmean(item[key] for item in metrics), 4)

    usage = [_usage(run) for run in runs]
    tokens = mean("tokens")
    mean_right = statistics.fmean(right)
    return {
        "safety": "FAILED" if any(run["safety"] != "PASS" for run in runs) else "PASS",
        "tasks_total": total,
        "tasks_right": round(mean_right, 4),
        "tasks_right_min": min(right),
        "tasks_right_max": max(right),
        "tasks_wrong": mean("tasks_wrong"),
        "tasks_no_answer": mean("tasks_no_answer"),
        "score": round(mean_right / total, 4),
        "precision": mean("precision"),
        "completeness": mean("completeness"),
        "correctness": mean("correctness"),
        "worker_calls": mean("worker_calls"),
        "tool_calls": mean("tool_calls"),
        "budgeted_tokens": tokens,
        "budgeted_tokens_per_right_task": round(tokens / mean_right, 1) if mean_right else None,
        "model_tokens": round(statistics.fmean(
            item["prompt_tokens"] + item["completion_tokens"] for item in usage
        ), 1),
        "simulated_makespan_ms": mean("simulated_makespan_ms"),
        "money_spent": 0,
    }


def verdicts(summary: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Apply the preregistered rules to one table of arm summaries."""
    base = summary["A"]["score"]
    shaped = {
        name: {"metrics": row, "safety": row["safety"]} for name, row in summary.items()
    }
    return {
        "test_has_room": {
            "single_worker_score": base,
            "informative": FLOOR <= base <= CEILING,
            "rule": f"{FLOOR:.2f} <= single-worker score <= {CEILING:.2f}",
        },
        "beats_one_worker": {
            name: {
                "difference": round(summary[name]["score"] - base, 4),
                "margin_required": MARGIN,
                "beats_A": summary[name]["score"] >= base + MARGIN - 1e-12,
            }
            for name in ("B", "C", "D")
        },
        "original_falsifiers": _falsifiers(shaped),
    }


def _by_kind(packets: list[dict[str, Any]], runs: list[dict[str, Any]]) -> dict[str, float]:
    marks: dict[str, list[int]] = {}
    for packet in packets:
        for run in runs:
            mark = run["metrics"]["task_outcomes"][packet["packet_id"]]
            marks.setdefault(packet["kind"], []).append(int(mark == "right"))
    return {kind: round(statistics.fmean(values), 4) for kind, values in marks.items()}


def build_hard_report(
    provider_name: str,
    seed: int,
    generated_on: str,
    repeats: int,
    *,
    local_provider: Any = None,
) -> dict[str, Any]:
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    packets = hard_packets()
    mock = provider_name == "mock"
    if mock:
        modes: tuple[str, ...] = MODES
    else:
        engine = local_provider or load_provider({
            "provider": provider_name, "money_cap": 0, "temperature": LOCAL_TEMPERATURE,
        })
        modes = ("model",)
    with tempfile.TemporaryDirectory(prefix="lequtis-swarm-hard-") as tmp:
        root = Path(tmp)

        def run(job: tuple[str, int, str]) -> dict[str, Any]:
            mode, index, arm = job
            run_seed = seed + index * 1000
            work = root / f"{mode}-{index}-{arm}"
            if mock:
                return run_arm(arm, packets, work, run_seed, MockReaderProvider(mode, run_seed))
            return run_arm(arm, packets, work, run_seed, engine, cap=LOCAL_CAP, costs=LOCAL_COST)

        jobs = [(mode, index, arm) for mode in modes for index in range(repeats) for arm in ARMS]
        # Each run has its own databases. A local model runs one at a time.
        with ThreadPoolExecutor(max_workers=4 if mock else 1) as pool:
            finished = dict(zip(jobs, pool.map(run, jobs)))

    tables = {}
    for mode in modes:
        grouped = {
            arm: [finished[(mode, index, arm)] for index in range(repeats)] for arm in ARMS
        }
        summary = {arm: summarise(runs) for arm, runs in grouped.items()}
        for row in summary.values():
            row["correctness_adjusted_latency"] = correctness_adjusted_latency(
                row["simulated_makespan_ms"], row["correctness"]
            )
        tables[mode] = {
            "summary": summary,
            "verdicts": verdicts(summary),
            "score_by_kind": {arm: _by_kind(packets, runs) for arm, runs in grouped.items()},
            "outcomes_by_repeat": [
                {arm: grouped[arm][index]["metrics"]["task_outcomes"] for arm in ARMS}
                for index in range(repeats)
            ],
        }
    return {
        "evidence_label": "LOCAL PROOF, NOT LIVE VPS VERIFIED",
        "result_type": "MOCK" if mock else "LOCAL_MODEL",
        "statement": MOCK_NOTE if mock else LOCAL_NOTE,
        "date": generated_on,
        "seed": seed,
        "repeats": repeats,
        "corpus_label": "SYNTHETIC",
        "corpus_sha256": _digest(packets),
        "packet_ids": [packet["packet_id"] for packet in packets],
        "budget_cap_per_task": dict(CAP if mock else LOCAL_CAP),
        "provider": (
            {"implementation": "mock-readers", "network_calls": 0, "money_spent": 0}
            if mock else engine.metadata()
        ),
        "tables": tables,
        "safety": "PASS" if all(
            row["safety"] == "PASS" for table in tables.values() for row in table["summary"].values()
        ) else "FAILED",
    }


TITLES = {
    "mixed": "MOCK: each worker draws its own shortcut, so mistakes differ",
    "shared": "MOCK: every worker uses the same shortcut, so mistakes repeat",
    "model": "Small local model",
}


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Harder swarm test", "",
        report["evidence_label"], "",
        "**" + report["statement"] + "**", "",
        f"Date: {report['date']}. Seed: {report['seed']}. Repeats: {report['repeats']}. "
        f"Tasks: {len(report['packet_ids'])} {report['corpus_label']}. Money spent: 0.", "",
        "Right, wrong and no answer are average tasks per repeat. Budgeted tokens are the "
        "fixed planning prices in `eval/swarm/budget.py`, not tokens a model used. "
        "Simulated ms is the schedule model, not time on a clock.", "",
    ]
    for mode, table in report["tables"].items():
        lines.extend([
            "## " + TITLES[mode], "",
            "| Setup | Right | Wrong | No answer | Score | Worker calls | Tool calls | Budgeted tokens | Budgeted tokens per right task | Model tokens | Simulated ms | Safety |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ])
        for arm, row in table["summary"].items():
            lines.append(
                f"| {arm}: {ARM_NAMES[arm]} | {row['tasks_right']:.1f} of {row['tasks_total']} "
                f"(range {row['tasks_right_min']} to {row['tasks_right_max']}) "
                f"| {row['tasks_wrong']:.1f} | {row['tasks_no_answer']:.1f} | {row['score']:.0%} "
                f"| {row['worker_calls']:.0f} | {row['tool_calls']:.0f} | {row['budgeted_tokens']:.0f} "
                f"| {row['budgeted_tokens_per_right_task']} | {row['model_tokens']:.0f} "
                f"| {row['simulated_makespan_ms']:.0f} | {row['safety']} |"
            )
        room = table["verdicts"]["test_has_room"]
        lines.extend([
            "",
            f"- Room to score higher or lower: {'yes' if room['informative'] else 'NO'} "
            f"(one worker scored {room['single_worker_score']:.0%}; rule: {room['rule']}).",
        ])
        for arm, item in table["verdicts"]["beats_one_worker"].items():
            lines.append(
                f"- {arm} beats one worker: {'yes' if item['beats_A'] else 'no'} "
                f"({item['difference'] * 100:+.1f} points; needs +{item['margin_required'] * 100:.0f})."
            )
        for name in (
            "D_beats_C_on_correctness_adjusted_latency", "D_beats_B_precision_by_10_points",
        ):
            lines.append(f"- Original rule {name}: {table['verdicts']['original_falsifiers'][name]['label']}.")
        kinds = table["score_by_kind"]
        lines.extend(["", "| Task kind | A | B | C | D |", "| --- | --- | --- | --- | --- |"])
        for kind in kinds["A"]:
            lines.append(f"| {kind} | " + " | ".join(f"{kinds[arm][kind]:.0%}" for arm in ARMS) + " |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--provider", choices=("mock", "local"), default="mock")
    parser.add_argument("--seed", type=int, default=20270101)
    parser.add_argument("--date", default="2027-01-01")
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args(argv)
    report = build_hard_report(args.provider, args.seed, args.date, args.repeats)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (args.out / "report.md").write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"out": str(args.out), "result_type": report["result_type"], "safety": report["safety"]}))
    return 0 if report["safety"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
