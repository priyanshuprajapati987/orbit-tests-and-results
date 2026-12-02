"""Deep tests for orbit/orbit/core/trace_bp.py (Loop 60/6)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import trace_bp as tb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(tb.trace_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(tb, "get_execution_tracer")
        self.tracer = p.start().return_value
        self.addCleanup(p.stop)


class ListTests(Base):
    def test_defaults(self):
        self.tracer.list_traces.return_value = [{"id": "t1"}]
        r = self.client.get("/api/traces")
        self.assertEqual(r.get_json(), {"traces": [{"id": "t1"}], "count": 1})
        self.tracer.list_traces.assert_called_once_with(
            limit=50, status="", agent_id="", query="",
        )

    def test_filters(self):
        self.tracer.list_traces.return_value = []
        r = self.client.get("/api/traces?limit=5&status=error&agent_id=queen&q=run")
        self.assertEqual(r.get_json(), {"traces": [], "count": 0})
        self.tracer.list_traces.assert_called_once_with(
            limit=5, status="error", agent_id="queen", query="run",
        )


class GetTests(Base):
    def test_found(self):
        self.tracer.get_trace.return_value = {"id": "t1", "spans": []}
        r = self.client.get("/api/traces/t1")
        self.assertEqual(r.get_json(), {"id": "t1", "spans": []})
        self.tracer.get_trace.assert_called_once_with("t1")

    def test_missing_404(self):
        self.tracer.get_trace.return_value = None
        r = self.client.get("/api/traces/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})


class StatsSlowestErrorsTests(Base):
    def test_stats(self):
        self.tracer.get_stats.return_value = {"total": 4}
        r = self.client.get("/api/traces/stats")
        self.assertEqual(r.get_json(), {"total": 4})

    def test_slowest_default(self):
        self.tracer.get_slowest.return_value = [{"id": "t1"}]
        r = self.client.get("/api/traces/slowest")
        self.assertEqual(r.get_json(), {"traces": [{"id": "t1"}]})
        self.tracer.get_slowest.assert_called_once_with(10)

    def test_slowest_custom(self):
        self.tracer.get_slowest.return_value = []
        r = self.client.get("/api/traces/slowest?limit=3")
        self.assertEqual(r.status_code, 200)
        self.tracer.get_slowest.assert_called_once_with(3)

    def test_errors_default(self):
        self.tracer.get_errors.return_value = [{"id": "e1"}]
        r = self.client.get("/api/traces/errors")
        self.assertEqual(r.get_json(), {"traces": [{"id": "e1"}]})
        self.tracer.get_errors.assert_called_once_with(20)

    def test_errors_custom(self):
        self.tracer.get_errors.return_value = []
        r = self.client.get("/api/traces/errors?limit=2")
        self.assertEqual(r.status_code, 200)
        self.tracer.get_errors.assert_called_once_with(2)

    def test_clear(self):
        r = self.client.post("/api/traces/clear")
        self.assertEqual(r.get_json(), {"status": "cleared"})
        self.tracer.clear.assert_called_once()


class ManualTests(Base):
    def test_manual_start(self):
        self.tracer.start_trace.return_value = "tid1"
        r = self.client.post("/api/traces/manual/start", json={"query": "q", "agent_id": "a"})
        self.assertEqual(r.get_json(), {"trace_id": "tid1"})
        self.tracer.start_trace.assert_called_once_with(query="q", agent_id="a")

    def test_manual_start_defaults(self):
        self.tracer.start_trace.return_value = "tid2"
        r = self.client.post("/api/traces/manual/start", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.tracer.start_trace.assert_called_once_with(query="", agent_id="")

    def test_manual_span_name_required(self):
        r = self.client.post("/api/traces/manual/t1/span", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "name required"})

    def test_manual_span_defaults(self):
        self.tracer.start_span.return_value = "sid1"
        r = self.client.post("/api/traces/manual/t1/span", json={"name": "step"})
        self.assertEqual(r.get_json(), {"span_id": "sid1"})
        self.tracer.start_span.assert_called_once_with(
            "t1", "step", span_type="custom", parent_id="", agent_id="",
            tool_name="", input_preview="",
        )

    def test_manual_span_all_fields(self):
        self.tracer.start_span.return_value = "sid2"
        r = self.client.post("/api/traces/manual/t1/span", json={
            "name": "n", "span_type": "llm", "parent_id": "p0", "agent_id": "a",
            "tool_name": "shell", "input_preview": "hi",
        })
        self.assertEqual(r.status_code, 200)
        self.tracer.start_span.assert_called_once_with(
            "t1", "n", span_type="llm", parent_id="p0", agent_id="a",
            tool_name="shell", input_preview="hi",
        )

    def test_manual_end_span_defaults(self):
        r = self.client.post("/api/traces/manual/t1/span/s1/end", json={})
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.tracer.end_span.assert_called_once_with(
            "t1", "s1", status="ok", error="", output_preview="",
            tokens_in=0, tokens_out=0, cost_usd=0.0,
        )

    def test_manual_end_span_all_fields(self):
        r = self.client.post("/api/traces/manual/t1/span/s1/end", json={
            "status": "error", "error": "bad", "output_preview": "out",
            "tokens_in": 10, "tokens_out": 20, "cost_usd": 0.5,
        })
        self.assertEqual(r.status_code, 200)
        self.tracer.end_span.assert_called_once_with(
            "t1", "s1", status="error", error="bad", output_preview="out",
            tokens_in=10, tokens_out=20, cost_usd=0.5,
        )

    def test_manual_end_trace_defaults(self):
        r = self.client.post("/api/traces/manual/t1/end", json={})
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.tracer.end_trace.assert_called_once_with(
            "t1", status="ok", result="", error="",
        )

    def test_manual_end_trace_all_fields(self):
        r = self.client.post("/api/traces/manual/t1/end", json={
            "status": "error", "result": "res", "error": "err",
        })
        self.assertEqual(r.status_code, 200)
        self.tracer.end_trace.assert_called_once_with(
            "t1", status="error", result="res", error="err",
        )


if __name__ == "__main__":
    unittest.main()
