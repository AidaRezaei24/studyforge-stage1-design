"""KUMA JSON-lines boundary for StudyForge's grounded question answering."""
import json
import sys
from contextlib import closing
from pathlib import Path

from .cli import create_controller
from .learning import LearningError
from .model import ModelError

MATERIAL = Path(__file__).resolve().parents[1] / "samples" / "design-patterns.md"


def answer(controller, course, question):
    if not isinstance(question, str) or not question.strip():
        return "Please provide a nonempty study question."
    try:
        result = controller.handle("ask", course=course, question=question)
    except (LearningError, ModelError) as error:
        return str(error)
    locations = {chunk["id"]: chunk["location"] for chunk in result["evidence"]}
    sources = "; ".join(locations[key] for key in result["citations"])
    return f'{result["text"]}\nSources: {sources}\nConfidence: {result["confidence"]}'


def run(inputs, outputs):
    controller = create_controller(":memory:")
    with closing(controller.facade.repo.connection):
        course = controller.handle("course_create", name="Software Design")["id"]
        report = controller.handle("import_materials", course=course, paths=[MATERIAL])
        if not report["imported"]:
            raise RuntimeError("Could not load the StudyForge evaluation material.")
        for line in inputs:
            try:
                request = json.loads(line)
                if not isinstance(request, dict) or not isinstance(request.get("id"), str):
                    raise ValueError
            except ValueError:
                print("Invalid evaluation request or missing string ID.", file=sys.stderr)
                continue
            output = answer(controller, course, request.get("input"))
            response = {"id": request["id"], "output": output, "telemetry_export_ok": False}
            print(json.dumps(response), file=outputs, flush=True)


if __name__ == "__main__":
    run(sys.stdin, sys.stdout)
