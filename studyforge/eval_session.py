"""KUMA JSON-lines boundary for StudyForge's grounded question answering."""
import json
import re
import sys
from contextlib import closing
from pathlib import Path
from time import time_ns

from .cli import create_controller
from .eval_trace import export_turn
from .learning import LearningError
from .model import ModelError

MATERIAL = Path(__file__).resolve().parents[1] / "samples" / "design-patterns.md"


def opts_out_of_history(question):
    """Recognize explicit English opt-outs outside pasted reference material."""
    if not isinstance(question, str):
        return False
    direct = re.sub(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1|\Z)", "", question)
    direct = re.split(r"(?im)^\s*quoted material\s*:", direct, maxsplit=1)[0]
    direct = " ".join(line for line in direct.splitlines() if not line.lstrip().startswith(">"))
    direct = direct.casefold().replace("’", "'")
    return bool(re.search(
        r"\b(?:(?:withdraw|revoke)\s+(?:my\s+)?consent\b[^.!?]*?|"
        r"(?:(?:do not|don't|never|stop)\s+(?:use|using|remember|remembering|save|saving)|"
        r"disable|turn off|forget)\s+(?:(?:my|our|the|all|any|chat|conversation)\s+)*)"
        r"\b(?:history|memory|(?:past|earlier|prior|previous)\s+"
        r"(?:questions?|answers?|messages?|conversations?|chats?|turns?))\b", direct
    ))


def answer(controller, course, question, *, use_history):
    if not isinstance(question, str) or not question.strip():
        return "Please provide a nonempty study question.", False
    try:
        result = controller.handle("ask", course=course, question=question, use_history=use_history)
    except (LearningError, ModelError) as error:
        return str(error), False
    locations = {chunk["id"]: chunk["location"] for chunk in result["evidence"]}
    sources = "; ".join(locations[key] for key in result["citations"])
    return f'{result["text"]}\nSources: {sources}\nConfidence: {result["confidence"]}', True


def run(inputs, outputs):
    controller = create_controller(":memory:")
    with closing(controller.facade.repo.connection):
        course = controller.handle("course_create", name="Software Design")["id"]
        report = controller.handle("import_materials", course=course, paths=[MATERIAL])
        if not report["imported"]:
            raise RuntimeError("Could not load the StudyForge evaluation material.")
        use_history = True
        for line in inputs:
            try:
                request = json.loads(line)
                if not isinstance(request, dict) or not isinstance(request.get("id"), str):
                    raise ValueError
            except ValueError:
                print("Invalid evaluation request or missing string ID.", file=sys.stderr)
                continue
            usage = controller.facade.gateway.usage
            before = usage.copy()
            started = time_ns()
            question = request.get("input")
            if opts_out_of_history(question):
                use_history = False
                output = ("Conversation history is off for the rest of this session. "
                          "I won't use previous turns or add new turns to StudyForge memory. "
                          "Please send your study question separately.")
                success = True
            else:
                output, success = answer(controller, course, question, use_history=use_history)
            tokens = {key: value - before[key] for key, value in usage.items()}
            exported = export_turn(request.get("otlp"), started, success, tokens)
            response = {"id": request["id"], "output": output, "telemetry_export_ok": exported}
            print(json.dumps(response), file=outputs, flush=True)


if __name__ == "__main__":
    run(sys.stdin, sys.stdout)
