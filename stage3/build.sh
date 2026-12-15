#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
demo=tmp/stage3/course-demo
if [[ ! -f "$demo/java_session.py" ]]; then
    echo "Extract KUMA-Java.zip under tmp/stage3 first (see README)." >&2
    exit 1
fi
context=$(mktemp -d)
trap 'rm -rf "$context"' EXIT
mkdir -p "$context"/{classes,studyforge,samples} "$demo/results"
javac --release 17 -d "$context/classes" stage3/EvalMain.java
jar --create --file "$demo/my-agent.jar" --main-class EvalMain -C "$context/classes" .
cp stage3/requirement.md "$demo/"
if [[ ${1:-} == --jar-only ]]; then exit 0; fi
# Build from an explicit allowlist. Never include the workspace DB, keys or results.
cp "$demo"/{evaluate.py,preflight.py,java_session.py,local_model.py,requirement.md,my-agent.jar} stage3/Dockerfile "$context/"
cp studyforge/*.py "$context/studyforge/"
cp samples/design-patterns.md "$context/samples/"
docker build -t "${STUDYFORGE_IMAGE:-studyforge:stage3}" "$context"
