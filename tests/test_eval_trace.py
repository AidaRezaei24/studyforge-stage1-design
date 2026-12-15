import io
import json
import unittest
from unittest.mock import patch

from studyforge.eval_session import run

try:
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
        ExportTraceServiceRequest, ExportTraceServiceResponse,
    )
    from opentelemetry.proto.trace.v1.trace_pb2 import Status
except ImportError:
    ExportTraceServiceRequest = None


def turn(**settings):
    otlp = {
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://127.0.0.1:12345/v1/traces",
        "OTEL_EXPORTER_OTLP_TRACES_PROTOCOL": "http/protobuf",
        "OTEL_EXPORTER_OTLP_TRACES_HEADERS": "Authorization=Bearer synthetic_token",
        **settings,
    }
    outputs = io.StringIO()
    run([json.dumps({"id": "1", "input": "astronomy", "otlp": otlp})], outputs)
    return json.loads(outputs.getvalue())


@patch("studyforge.eval_trace.HTTPConnection")
class TraceTests(unittest.TestCase):
    def test_untrusted_settings_never_send(self, connection):
        for url in ("http://example.org:12345/v1/traces", "http://127.0.0.1:90000/v1/traces",
                    "http://127.0.0.1:12345@other.com/v1/traces"):
            self.assertFalse(turn(OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=url)["telemetry_export_ok"])
        self.assertFalse(turn(OTEL_EXPORTER_OTLP_TRACES_HEADERS="bad")["telemetry_export_ok"])
        connection.assert_not_called()

    @unittest.skipUnless(ExportTraceServiceRequest, "requires KUMA OTLP extra")
    def test_step_trace_is_metadata_only_and_delivery_is_checked(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "application/x-protobuf"
        result = ExportTraceServiceResponse()
        response.read.return_value = result.SerializeToString()
        self.assertTrue(turn()["telemetry_export_ok"])
        connection.assert_called_once_with("127.0.0.1", 12345, timeout=3)
        body = connection.return_value.request.call_args.args[2]
        self.assertNotIn(b"astronomy", body)
        self.assertNotIn(b"synthetic_token", body)
        span = ExportTraceServiceRequest.FromString(body).resource_spans[0].scope_spans[0].spans[0]
        self.assertEqual(span.status.code, Status.STATUS_CODE_ERROR)
        self.assertLessEqual(span.start_time_unix_nano, span.end_time_unix_nano)
        result.partial_success.rejected_spans = 1
        response.read.return_value = result.SerializeToString()
        self.assertFalse(turn()["telemetry_export_ok"])
        connection.return_value.request.side_effect = TimeoutError
        failed = turn()
        self.assertFalse(failed["telemetry_export_ok"])
        self.assertIn("Insufficient course evidence", failed["output"])
