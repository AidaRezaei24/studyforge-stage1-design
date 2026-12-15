"""Full feature journeys with real persistence; only the remote model is a test double."""
import contextlib
from datetime import date, timedelta
import http.client
from http.server import HTTPServer
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from studyforge.cli import main, parser, request_from_args
from studyforge.core import SQLiteRepository, StudyAgentFacade, StudyController
from studyforge.gui import make_handler
from studyforge.learning import LearningError, LearningService
from studyforge.model import InvalidModelOutput, ModelError


class EvidenceModel:
    """Schema-valid responses exclusively for deterministic integration tests."""
    def __init__(self):
        self.requests = []

    def generate(self, task, evidence, payload):
        self.requests.append((task, evidence, payload))
        self_citations = [evidence[0]["id"]] if evidence else []
        if task == "summary":
            return {"text": "Observer notifies subscribers; Strategy exchanges algorithms.", "citations": self_citations}
        if task == "answer":
            return {"text": "Observer notifies subscribers on state changes.", "citations": self_citations, "confidence": "high"}
        if task == "concepts":
            return {"nodes": [{"name": name, "confidence": .9, "citations": self_citations} for name in ["Observer", "Strategy"]],
                    "edges": [{"source": "Observer", "target": "Strategy", "type": "related-to", "confidence": .8, "citations": self_citations}]}
        if task == "flashcards":
            return {"cards": [{"front": f"Explain Observer case {i + 1}.", "back": "It notifies subscribers.", "topic": "Observer", "citations": self_citations} for i in range(payload["count"])]}
        if task == "quiz":
            return {"items": [{"question": f"Explain Observer case {i + 1}.", "type": "choice" if i % 2 == 0 else "free",
                               "options": ["Observer", "Adapter"], "answer": "Observer", "rubric": "Identify notification of subscribers.",
                               "topic": "Observer", "citations": self_citations} for i in range(payload["count"])]}
        if task == "plan":
            return {"topics": ["Observer", "Strategy"]}
        if task == "grade":
            return {"score": .8, "confidence": .9, "feedback": "Names subscriber notification; misses details."}
        raise AssertionError(f"Unexpected model task {task}")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "workspace.db"
        self.repo = SQLiteRepository(self.db)
        self.addCleanup(lambda: self.repo.close())
        self.model = EvidenceModel()
        self.controller = StudyController(StudyAgentFacade(self.repo, self.model))
        self.material = Path(self.temp.name) / "patterns.md"
        self.material.write_text("Observer notifies subscribers when state changes. Strategy defines interchangeable algorithms. Adapter translates interfaces.")

    def cli(self, argv):
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = main(argv, self.controller)
        self.assertEqual(code, 0, error.getvalue())
        return json.loads(output.getvalue())

    def journey(self, invoke):
        course = invoke(["course", "create", "Design course"])["id"]
        scope = ["--course", course]
        imported = invoke(["material", "import", str(self.material), *scope])
        self.assertEqual(len(imported["imported"]), 1)
        material = imported["imported"][0]
        summary = invoke(["summarize", *scope, "--material", material["id"]])
        graph = invoke(["concepts", *scope])
        answer = invoke(["ask", *scope, "How does Observer notify subscribers?"])
        deadline = (date.today() + timedelta(days=2)).isoformat()
        plan = invoke(["plan", *scope, "--goal", "Observer and Strategy", "--deadline", deadline, "--approve"])
        self.assertEqual(plan["status"], "approved")
        deck = invoke(["flashcards", *scope, "--topic", "Observer", "--count", "2"])
        due = invoke(["due-cards", *scope, "--deck-id", deck["id"]])
        self.assertEqual(len(due["cards"]), 2)
        for _ in range(2):
            invoke(["review", "--card-id", deck["cards"][0]["id"], "--rating", "0"])
        quiz = invoke(["quiz", *scope, "--topic", "Observer", "--count", "2"])
        answers = {item["id"]: "Observer" for item in quiz["items"]}
        attempt = invoke(["grade", "--quiz-id", quiz["id"], "--attempt-id", "submission-one", "--answers", json.dumps(answers)])
        self.assertEqual(attempt["score"], .9)
        self.assertEqual([r["confidence"] for r in attempt["results"]], [1, .9])
        adaptation = invoke(["adapt", *scope, "--minutes", "10", "--confirm"])
        self.assertEqual(adaptation["status"], "generated")
        self.assertEqual(adaptation["practice"]["difficulty"], "intermediate")
        progress = invoke(["progress", *scope])
        self.assertEqual(progress["topics"][0]["sample_size"], 4)
        self.assertEqual(progress["topics"][0]["mastery"], .45)
        calendar = Path(self.temp.name) / "study.ics"
        schedule = ["reminder", "--plan-id", plan["id"], "--export-path", str(calendar)]
        preview = invoke(schedule)
        self.assertEqual(preview["status"], "confirmation_required")
        self.assertFalse(calendar.exists())
        self.assertEqual(self.repo.list("reminder", course), [])
        reminders = invoke([*schedule, "--confirm"])
        self.assertEqual(reminders["status"], "confirmed")
        self.assertEqual(len(reminders["reminders"]), 2)
        self.assertEqual(calendar.read_text().count("BEGIN:VEVENT"), 2)
        self.assertEqual([item["id"] for item in preview["reminders"]],
                         [item["id"] for item in reminders["reminders"]])
        invoke([*schedule, "--confirm"])
        self.assertEqual(len(self.repo.list("reminder", course)), 2)
        session = invoke(["session", *scope, "--goal", "Observer", "--minutes", "10"])
        action = ["session-action", "--session-id", session["id"]]
        invoke([*action, "pause"])
        invoke([*action, "resume"])
        learned = invoke([*action, "advance"])
        with patch.object(self.model, "generate", side_effect=ModelError("Interrupted")):
            interrupted = invoke([*action, "advance"])
        self.assertEqual(interrupted["state"], "paused")
        self.assertEqual(interrupted["resume_state"], "practice")
        self.assertEqual(interrupted["results"], learned["results"])
        self.assertEqual(self.repo.get(session["id"], "session"), interrupted)
        self.assertEqual(invoke([*action, "resume"])["state"], "practice")
        retried = invoke([*action, "advance"])
        self.assertNotIn("error", retried)
        self.assertEqual(retried["results"][:1], learned["results"])
        session = invoke([*action, "advance"])
        self.assertEqual(session["state"], "completed")
        self.assertEqual([s["step"] for s in session["results"]], ["learn", "practice", "review"])
        for artifact in [summary, answer, graph, deck, quiz, adaptation["practice"]]:
            allowed = {e["id"] for e in artifact["evidence"]}
            rows = artifact.get("cards", artifact.get("items", artifact.get("nodes", [artifact])))
            for row in rows + artifact.get("edges", []):
                self.assertTrue(row["citations"])
                self.assertLessEqual(set(row["citations"]), allowed)
            self.assertTrue(all(e["location"].startswith("patterns.md") for e in artifact["evidence"]))
        return course, material, session, attempt

    def assert_reopened(self, snapshots):
        course, material, session, attempt = snapshots
        self.repo.close()
        self.repo = SQLiteRepository(self.db)
        self.assertEqual(self.repo.get(material["id"], "material")["chunks"], material["chunks"])
        self.assertEqual(self.repo.get(session["id"], "session")["state"], "completed")
        self.assertEqual(self.repo.get(attempt["id"], "attempt")["rubric_snapshot"], attempt["rubric_snapshot"])
        fresh = StudyController(StudyAgentFacade(self.repo, self.model))
        self.assertEqual(fresh.handle("progress", course=course)["completed_sessions"], 1)

    def test_cli_full_feature_journey_and_reopen(self):
        self.assert_reopened(self.journey(self.cli))

    def test_each_content_strategy_rejects_unresolved_citations_before_saving(self):
        course = self.controller.handle("course_create", name="Citation validation")["id"]
        self.controller.handle("import_materials", course=course, paths=[str(self.material)])
        generate = self.model.generate
        for action, kind, collection, params in [
            ("summarize", "summary", None, {}),
            ("ask", "conversation", None, {"question": "Explain Observer"}),
            ("concepts", "graph", "nodes", {}),
            ("concepts", "graph", "edges", {}),
            ("flashcards", "deck", "cards", {"count": 2}),
            ("quiz", "quiz", "items", {"count": 2}),
        ]:
            def invalid(task, evidence, payload):
                result = generate(task, evidence, payload)
                row = result[collection][-1] if collection else result
                row["citations"] = ["unknown:1"]
                return result

            with self.subTest(action=action, collection=collection):
                with patch.object(self.model, "generate", side_effect=invalid) as provider:
                    with self.assertRaisesRegex(LearningError, "unresolved citations"):
                        self.controller.handle(action, course=course, **params)
                    self.assertEqual(provider.call_count, 2)
                self.assertEqual(self.repo.list(kind, course), [])

    def test_cli_short_daily_plan_uses_requested_session_length(self):
        course = self.cli(["course", "create", "Short daily sessions"])["id"]
        self.cli(["material", "import", str(self.material), "--course", course])
        plan = self.cli(["plan", "--course", course, "--goal", "Observer and Strategy",
                         "--deadline", (date.today() + timedelta(days=2)).isoformat(),
                         "--minutes-per-day", "10", "--session-minutes", "5"])
        self.assertEqual(10, plan["minutes_per_day"])
        self.assertEqual([5, 5], [session["minutes"] for session in plan["sessions"]])
        self.assertEqual([0, 1], [session["daily_slot"] for session in plan["sessions"]])

    def test_cli_import_errors_fail_without_discarding_successful_files(self):
        course = self.cli(["course", "create", "Import status"])["id"]
        missing = str(Path(self.temp.name) / "missing.md")
        for paths in ([missing], [str(self.material), missing]):
            with self.subTest(paths=paths):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = main(["material", "import", *paths, "--course", course], self.controller)
                result = json.loads(output.getvalue())
                self.assertEqual(1, code)
                self.assertEqual(missing, result["errors"][0]["path"])
                self.assertEqual(int(str(self.material) in paths), len(result["imported"]))
        self.assertEqual(1, len(self.repo.list("material", course)))
        duplicate = self.cli(["material", "import", str(self.material), "--course", course])
        self.assertEqual(1, len(duplicate["duplicates"]))

    def test_http_full_feature_journey_and_reopen(self):
        server = HTTPServer(("127.0.0.1", 0), make_handler(self.controller, "workflow-token"))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = http.client.HTTPConnection("127.0.0.1", server.server_port)
        def invoke(argv):
            action, params = request_from_args(parser().parse_args(argv))
            client.request("POST", "/api/action", json.dumps({"action": action, "params": params}),
                           {"Content-Type": "application/json", "X-StudyForge-Token": "workflow-token"})
            response = client.getresponse()
            value = json.loads(response.read())
            self.assertEqual(response.status, 200, value)
            return value["result"]
        try:
            snapshots = self.journey(invoke)
        finally:
            client.close()
            server.shutdown()
            server.server_close()
            thread.join()
        self.assert_reopened(snapshots)

    def test_malformed_json_retries_once_but_configuration_does_not(self):
        course = self.controller.handle("course_create", name="Course")["id"]
        self.controller.handle("import_materials", course=course, paths=[str(self.material)])
        class BrokenModel:
            def __init__(self, error):
                self.calls, self.error = 0, error
            def generate(self, *args, **kwargs):
                self.calls += 1
                raise self.error
        for error, count in [(InvalidModelOutput("malformed JSON"), 2), (ModelError("missing key"), 1)]:
            gateway = BrokenModel(error)
            learning = LearningService(self.repo, gateway, self.controller.facade.events)
            with self.assertRaises(ValueError):
                learning.summarize(course)
            self.assertEqual(gateway.calls, count)
        self.assertEqual(self.repo.list("summary", course), [])


if __name__ == "__main__":
    unittest.main()
