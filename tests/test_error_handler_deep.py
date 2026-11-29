"""Deep tests for orbit/orbit/core/_error_handler.py (Loop 26/5)."""
import unittest
from unittest import mock
from flask import Flask
from orbit.orbit.core import _error_handler as eh

class JsonErrorHandlerTests(unittest.TestCase):
    def test_success(self):
        app = Flask(__name__)
        @app.route("/ok")
        @eh.json_error_handler
        def ok():
            return {"status": "ok"}, 200
        with app.test_client() as c:
            r = c.get("/ok")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json(), {"status": "ok"})

    def test_exception_returns_json_500(self):
        app = Flask(__name__)
        @app.route("/boom")
        @eh.json_error_handler
        def boom():
            raise ValueError("something broke")
        with app.test_client() as c:
            r = c.get("/boom")
            self.assertEqual(r.status_code, 500)
            data = r.get_json()
            self.assertEqual(data["error"], "something broke")
            self.assertEqual(data["route"], "boom")
            self.assertEqual(data["type"], "ValueError")

    def test_logger_called(self):
        app = Flask(__name__)
        @app.route("/boom2")
        @eh.json_error_handler
        def boom2():
            raise RuntimeError("x")
        with mock.patch.object(eh, "logger") as lg:
            with app.test_client() as c:
                c.get("/boom2")
            lg.exception.assert_called_once()

    def test_preserves_name(self):
        def f():
            pass
        w = eh.json_error_handler(f)
        self.assertEqual(w.__name__, "f")

if __name__ == "__main__":
    unittest.main()
