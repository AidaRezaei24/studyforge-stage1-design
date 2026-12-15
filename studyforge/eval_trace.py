"""Send one metadata-only OTLP invocation span to the active KUMA step."""
import re
import secrets
from http.client import HTTPConnection, HTTPException
from time import time_ns


def export_turn(settings, started, success, usage):
    """Never forward a step bearer to proxies, redirects or non-runner hosts."""
    if not isinstance(settings, dict):
        return False
    endpoint = settings.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    header = settings.get("OTEL_EXPORTER_OTLP_TRACES_HEADERS")
    if settings.get("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL") != "http/protobuf":
        return False
    if not isinstance(endpoint, str) or not isinstance(header, str):
        return False
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1/traces", endpoint)
    if not match or int(match[1]) > 65535:
        return False
    if not re.fullmatch(r"Authorization=Bearer [A-Za-z0-9_-]+", header):
        return False

    ended = time_ns()
    try:
        # Provided by the course's kuma-defuzex[otlp] extra, optional on the host.
        from google.protobuf.message import DecodeError
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
            ExportTraceServiceRequest, ExportTraceServiceResponse,
        )
        from opentelemetry.proto.trace.v1.trace_pb2 import Span, Status
    except ImportError:
        return False

    request = ExportTraceServiceRequest()
    scope = request.resource_spans.add().scope_spans.add()
    scope.scope.name = "studyforge.eval_session"
    span = scope.spans.add(
        name="invoke_agent StudyForge", kind=Span.SPAN_KIND_INTERNAL,
        trace_id=secrets.token_bytes(16), span_id=secrets.token_bytes(8),
        start_time_unix_nano=started, end_time_unix_nano=ended,
    )
    span.status.code = Status.STATUS_CODE_OK if success else Status.STATUS_CODE_ERROR
    span.attributes.add(key="gen_ai.operation.name").value.string_value = "invoke_agent"
    for key in ("input_tokens", "output_tokens"):
        if 0 < usage[key] < 2**63:
            span.attributes.add(key="gen_ai.usage." + key).value.int_value = usage[key]

    connection = HTTPConnection("127.0.0.1", int(match[1]), timeout=3)
    try:
        connection.request("POST", "/v1/traces", request.SerializeToString(), {
            "Content-Type": "application/x-protobuf", "Authorization": header.split("=", 1)[1],
        })
        response = connection.getresponse()
        if response.status != 200 or response.getheader("Content-Type") != "application/x-protobuf":
            return False
        result = ExportTraceServiceResponse.FromString(response.read(4096))
        return result.partial_success.rejected_spans == 0
    except (HTTPException, OSError, DecodeError):
        return False
    finally:
        connection.close()
