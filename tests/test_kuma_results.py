import json
import tempfile
import unittest
from pathlib import Path

from scripts.check_kuma_results import check_batch, check_run


class KumaResultsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def fixture(self, number, status="pass"):
        run = f"run_{number:032x}"
        log = self.root / f"official-{number}.log"
        log.write_text(f"Report: {run}.json\nRun state: report_ready\nStatus: {status}\n")
        case_id = f"case-{number}"
        report = {"run_id": run, "status": status, "extensions": {"case_id": case_id}}
        (self.root / f"{run}.json").write_text(json.dumps(report))
        steps = [{"step_id": "a"}, {"step_id": "b"}]
        case = {"origin": "official", "case": {"case_id": case_id, "steps": steps}}
        (self.root / f"{run}-case.json").write_text(json.dumps(case))
        folder = self.root / ".kuma" / "runs" / run / "submissions"
        folder.mkdir(parents=True)
        for i, value in enumerate("ab"):
            item = {"status": "completed", "input_id": value, "output": "answer"}
            (folder / f"step-{i:04d}.json").write_text(json.dumps(item))
        return log

    def test_ten_runs_preserve_judgments_and_count_turns_separately(self):
        statuses = ["pass"] * 8 + ["issue", "insufficient_evidence"]
        logs = [self.fixture(i, status) for i, status in enumerate(statuses)]
        rows = check_batch(self.root, logs)
        self.assertEqual([row[2] for row in rows], statuses)
        self.assertEqual(sum(row[1] for row in rows), 20)
        with self.assertRaisesRegex(ValueError, "distinct"):
            check_batch(self.root, logs[:-1] + logs[:1])

    def test_swapped_case_with_identical_step_ids(self):
        log = self.fixture(1)
        self.fixture(2)
        first, second = sorted(self.root.glob("run_*-case.json"))
        first.write_bytes(second.read_bytes())
        with self.assertRaisesRegex(ValueError, "Case ID"):
            check_run(self.root, log)

    def test_incomplete_or_inconsistent_run(self):
        log = self.fixture(1)
        for field in ("report_ready", "pass"):
            original = log.read_text()
            log.write_text(original.replace(field, "other"))
            with self.assertRaises(ValueError):
                check_run(self.root, log)
            log.write_text(original)
        path = next(self.root.rglob("step-0001.json"))
        path.write_text(path.with_name("step-0000.json").read_text())
        with self.assertRaisesRegex(ValueError, "match input"):
            check_run(self.root, log)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "count"):
            check_run(self.root, log)
