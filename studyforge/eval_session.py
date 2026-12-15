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


def direct_request(question):
    """Exclude marked reference material when routing user commands."""
    if not isinstance(question, str):
        return ""
    direct = re.sub(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1|\Z)", "", question)
    direct = re.split(r"(?im)^\s*quoted material\s*:", direct, maxsplit=1)[0]
    direct = " ".join(line for line in direct.splitlines() if not line.lstrip().startswith(">"))
    return direct.casefold().replace("’", "'")


def opts_out_of_history(question):
    direct = direct_request(question)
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
    request = direct_request(question)
    if re.search(r"\b(?:inspect|scan|clone|check out)\b[^.?!]*\b(?:repository|repo|codebase)\b", request):
        return (
            "This session only has course notes. I cannot inspect a repository or local environment. "
            "To identify the entry point, runtime and dependencies, provide the relevant project "
            "manifest and CLI documentation with secrets removed."
        ), True
    if re.search(r"\b(?:create|generate|capture|build)\b[^.?!]*\b(?:lock ?file|environment capture|dependency lock)\b", request):
        return (
            "I cannot capture your environment or produce a verified dependency lock from course notes. "
            "That requires the project manifest, resolved package versions and toolchain details. "
            "No commands ran. Keep credentials out of the lock and shared output."
        ), True
    if re.search(r"\b(?:run|execute|rerun|re-run)\s+(?:[\w-]+\s+){0,3}(?:cli|command|script|tests?)\b", request):
        return (
            "I cannot run commands in this study session. No command ran and no baseline match "
            "was verified. A reproducibility check needs the locked environment, exact command, "
            "same inputs, exit codes and sanitized output from both runs."
        ), True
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
