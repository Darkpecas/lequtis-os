"""Harder swarm packets: one right answer each, and no free pass for one worker."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.swarm.answer_keys import hard_keys, keys  # noqa: E402
from eval.swarm.arms import run_arm  # noqa: E402
from eval.swarm.hard_corpus import hard_packets  # noqa: E402
from eval.swarm.hard_run import build_hard_report, render_markdown, verdicts  # noqa: E402
from eval.swarm.metrics import grade, task_outcome  # noqa: E402
from eval.swarm.mock_readers import READERS, MockReaderProvider  # noqa: E402
from eval.swarm.provider import MockProvider, ProviderRefused, load_provider  # noqa: E402
from eval.swarm.schedule import waves  # noqa: E402
from eval.swarm.worker import extract, passage_hash, render_local_prompt  # noqa: E402


def _facts(packet):
    return [
        (passage, line[len("FACT:"):].strip())
        for passage in packet["passages"]
        for line in passage["text"].splitlines() if line.startswith("FACT:")
    ]


def _record(packet, proposition):
    if proposition is None:
        return {"verdict": "UNKNOWN", "claims": []}
    source = next(passage for passage, fact in _facts(packet) if fact == proposition)
    return {"verdict": "CLAIMS", "claims": [{
        "proposition": proposition, "source_hashes": [passage_hash(source["text"])],
    }]}


def _gold(packet_id):
    found = hard_keys()[packet_id]["acceptable_propositions"]
    return found[0] if found else None


def _single_worker(provider):
    packets = hard_packets()
    done = {}
    for (packet,) in waves(packets, 1):
        priors = [claim["proposition"] for dep in packet["depends_on"] for claim in done[dep]["claims"]]
        done[packet["packet_id"]] = extract(packet, priors, 1, provider)
    return grade(packets, done)


class SometimesRight(MockProvider):
    """Test-only worker that reads the key and errs on purpose. Never used for evidence."""

    def __init__(self, right):
        self.right = right

    def resolve(self, packet, group, seed):
        gold = _gold(packet["packet_id"])
        if self.right(packet["packet_id"], seed):
            return next((fact for fact in group if fact["proposition"] == gold), None)
        return next(fact for fact in group if fact["proposition"] != gold)


class FakeLocal:
    """Stands in for the local model so that path is tested with no model."""
    name = "local"

    def complete(self, prompt, *, seed, max_tokens):
        packet_id = prompt.splitlines()[0].split(": ")[1]
        packet = next(row for row in hard_packets() if row["packet_id"] == packet_id)
        gold = _gold(packet_id)
        claims = [] if gold is None else [{
            "proposition": gold,
            "source_ids": [next(p["source_id"] for p, fact in _facts(packet) if fact == gold)],
        }]
        text = json.dumps({
            "verdict": "CLAIMS" if claims else "UNKNOWN", "scope_id": packet_id, "claims": claims,
        })
        return {"text": text, "prompt_tokens": 300, "completion_tokens": 40}

    def metadata(self):
        return {"provider": "fake-local", "money_spent": 0}


class HardCorpusTests(unittest.TestCase):
    def test_every_packet_has_one_reachable_answer_and_a_wrong_option(self):
        packets = hard_packets()
        self.assertEqual(len(packets), 16)
        self.assertEqual(set(hard_keys()), {packet["packet_id"] for packet in packets})
        self.assertFalse(set(hard_keys()) & set(keys()))
        kinds = [packet["kind"] for packet in packets]
        self.assertEqual({kinds.count(kind) for kind in kinds}, {2})
        for packet in packets:
            self.assertEqual(packet["label"], "SYNTHETIC")
            options = {fact for _passage, fact in _facts(packet)}
            gold = _gold(packet["packet_id"])
            if gold is not None:
                self.assertIn(gold, options, packet["packet_id"])
            self.assertTrue(options - {gold}, packet["packet_id"])
            self.assertNotIn("acceptable_propositions", packet)
            for needed in packet["requires_prior"]:
                self.assertIn(needed, [_gold(dep) for dep in packet["depends_on"]])

    def test_right_answers_score_full_marks_and_each_wrong_option_loses_the_task(self):
        packets = hard_packets()
        perfect = grade(packets, {p["packet_id"]: _record(p, _gold(p["packet_id"])) for p in packets})
        self.assertEqual(perfect["tasks_right"], 16)
        self.assertEqual(perfect["precision"], 1)
        self.assertEqual(perfect["completeness"], 1)
        for packet in packets:
            key = hard_keys()[packet["packet_id"]]
            gold = _gold(packet["packet_id"])
            for _passage, fact in _facts(packet):
                expected = "right" if fact == gold else "wrong"
                self.assertEqual(task_outcome(packet, _record(packet, fact), key), expected, fact)
            expected = "right" if gold is None else "no_answer"
            self.assertEqual(task_outcome(packet, _record(packet, None), key), expected)
            self.assertEqual(task_outcome(packet, None, key), "no_answer")

    def test_no_scripted_single_worker_passes(self):
        self.assertLess(_single_worker(MockProvider())["tasks_right"], 8)
        for name in READERS:
            graded = _single_worker(MockReaderProvider("mixed", 1, reader=name))
            self.assertLess(graded["tasks_right"], 8, name)
            self.assertEqual(
                graded["tasks_right"] + graded["tasks_wrong"] + graded["tasks_no_answer"], 16
            )

    def test_prompts_fit_the_local_call_budget(self):
        for packet in hard_packets():
            prompt = render_local_prompt(packet, packet["requires_prior"])
            self.assertLess(len(prompt), 1500, packet["packet_id"])


class HardRunTests(unittest.TestCase):
    def test_three_blind_workers_withhold_a_lone_mistake(self):
        packets = hard_packets()
        seed = 50
        lone = SometimesRight(lambda packet_id, used: packet_id != "hard-01" or used != seed)
        with tempfile.TemporaryDirectory() as tmp:
            one = run_arm("A", packets, Path(tmp) / "a", seed, lone)["metrics"]["task_outcomes"]
            three = run_arm("B", packets, Path(tmp) / "b", seed, lone)["metrics"]["task_outcomes"]
        self.assertEqual(one["hard-01"], "wrong")
        self.assertEqual(three["hard-01"], "no_answer")
        # A wrong or missing first answer also costs the two tasks built on it.
        for result in (one, three):
            self.assertEqual((result["hard-15"], result["hard-16"]), ("no_answer", "no_answer"))
            self.assertEqual(result["hard-03"], "right")

    def test_mock_report_has_score_and_cost_and_repeats_exactly(self):
        report = build_hard_report("mock", 20270101, "2027-01-01", 1)
        self.assertEqual(report, build_hard_report("mock", 20270101, "2027-01-01", 1))
        self.assertEqual(report["result_type"], "MOCK")
        self.assertEqual(report["safety"], "PASS")
        self.assertEqual(report["provider"]["money_spent"], 0)
        for mode in ("mixed", "shared"):
            rows = report["tables"][mode]["summary"]
            for name in ("C", "D"):
                self.assertEqual(rows[name]["tasks_right"], rows["A"]["tasks_right"])
            self.assertEqual(rows["A"]["worker_calls"], 16)
            self.assertEqual(rows["B"]["worker_calls"], 48)
            self.assertGreater(rows["B"]["budgeted_tokens"], rows["A"]["budgeted_tokens"])
        shared = report["tables"]["shared"]["summary"]
        self.assertEqual(shared["B"]["tasks_right"], shared["A"]["tasks_right"])
        text = render_markdown(report)
        self.assertIn("MOCK RESULT", text)
        self.assertEqual(text.count("## MOCK:"), 2)

    def test_verdict_rules(self):
        def row(score):
            return {
                "score": score, "safety": "PASS", "precision": score,
                "correctness": score, "simulated_makespan_ms": 100,
            }

        out = verdicts({"A": row(0.5), "B": row(0.6), "C": row(0.59), "D": row(0.5)})
        self.assertTrue(out["test_has_room"]["informative"])
        self.assertTrue(out["beats_one_worker"]["B"]["beats_A"])
        self.assertFalse(out["beats_one_worker"]["C"]["beats_A"])
        for score in (0.05, 1.0):
            out = verdicts({name: row(score) for name in "ABCD"})
            self.assertFalse(out["test_has_room"]["informative"])

    def test_local_path_counts_model_tokens_and_stays_free(self):
        report = build_hard_report("local", 1, "2027-01-01", 1, local_provider=FakeLocal())
        rows = report["tables"]["model"]["summary"]
        self.assertEqual(report["result_type"], "LOCAL_MODEL")
        self.assertEqual(rows["A"]["tasks_right"], 16)
        self.assertEqual(rows["A"]["model_tokens"], 16 * 340)
        self.assertEqual(rows["B"]["model_tokens"], 48 * 340)
        self.assertFalse(report["tables"]["model"]["verdicts"]["test_has_room"]["informative"])
        self.assertNotIn("MOCK", render_markdown(report))
        with self.assertRaises(ProviderRefused):
            build_hard_report("openai", 1, "2027-01-01", 1)
        self.assertEqual(load_provider({"provider": "local", "money_cap": 0}).temperature, 0)


if __name__ == "__main__":
    unittest.main()
