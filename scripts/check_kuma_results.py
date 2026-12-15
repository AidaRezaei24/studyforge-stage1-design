"""Check local KUMA evidence consistency without printing prompts or answers.

Usage: python scripts/check_kuma_results.py tmp/stage3/course-demo/results tmp/stage3/official-*.log
Supply the ten original runner logs only. Retests and preflights stay separate.
This checks completeness, not authenticity, answer quality or publication safety.
"""
import argparse
import json
import re
from pathlib import Path


class EvidenceError(ValueError):
    """A diagnostic safe to display without including private evidence."""


def read_object(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise EvidenceError("Expected a JSON object")
    return value


def check_run(results, log):
    lines = log.read_text(encoding="utf-8").splitlines()
    reports = [line for line in lines if line.startswith("Report:")]
    match = re.fullmatch(r"Report: (run_[0-9a-f]{32})\.json", reports[0]) if len(reports) == 1 else None
    if not match or "Run state: report_ready" not in lines:
        raise EvidenceError("Expected one completed run per log")
    run_id = match.group(1)
    report = read_object(results / f"{run_id}.json")
    status = report["status"]
    if report["run_id"] != run_id or status not in ("pass", "issue", "insufficient_evidence"):
        raise EvidenceError("Invalid report identity or status")
    if f"Status: {status}" not in lines:
        raise EvidenceError("Judge status differs from log")
    artifact = read_object(results / f"{run_id}-case.json")
    case_id = artifact["case"]["case_id"]
    if not isinstance(case_id, str) or not case_id or case_id != report["extensions"]["case_id"]:
        raise EvidenceError("Case ID differs from Judge report")
    steps = artifact["case"]["steps"]
    if artifact["origin"] != "official" or not isinstance(steps, list) or not steps:
        raise EvidenceError("Expected an official case with inputs")
    submissions = results / ".kuma" / "runs" / run_id / "submissions"
    paths = sorted(submissions.glob("step-*.json"))
    if len(paths) != len(steps):
        raise EvidenceError("Submission count differs from input count")
    for i, (step, path) in enumerate(zip(steps, paths)):
        submission = read_object(path)
        if path.name != f"step-{i:04d}.json" or submission["input_id"] != step["step_id"]:
            raise EvidenceError("Submission does not match input")
        if submission["status"] != "completed" or not isinstance(submission["output"], str):
            raise EvidenceError("Missing completed text response")
    return run_id, len(steps), status


def check_batch(results, logs):
    rows = [check_run(results, log) for log in logs]
    if len(rows) != 10 or len({row[0] for row in rows}) != 10:
        raise EvidenceError("Expected ten distinct runs")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        rows = check_batch(args.results, args.logs)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        # Never echo malformed JSON, file contents or untrusted identifiers.
        parser.error(str(exc) if isinstance(exc, EvidenceError) else "Missing or malformed evidence")
    for run_id, count, status in rows:
        print(f"{run_id}  inputs={count}  judge={status}")
    print(f"Verified {len(rows)} distinct reports and {sum(row[1] for row in rows)} submissions.")
