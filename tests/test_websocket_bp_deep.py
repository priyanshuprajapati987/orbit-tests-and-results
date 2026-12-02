"""Deep tests for orbit/orbit/core/websocket_bp.py (Loop 56/3)."""
import unittest
from unittest import mock

from orbit.orbit.core import websocket_bp as wb


class _FakeSocketIO:
    """Captures handlers registered through @sio.on(name)."""

    def __init__(self, app, **kwargs):
        self.app = app
        self.kwargs = kwargs
        self.handlers = {}
        self.emitted = []

    def on(self, name):
        def decorator(func):
            self.handlers[name] = func
            return func

        return decorator

    def emit(self, event, payload):
        self.emitted.append((event, payload))


class CreateTests(unittest.TestCase):
    def test_import_error_returns_none(self):
        import sys

        with mock.patch.dict(sys.modules, {"flask_socketio": None}), \
                mock.patch.object(wb.logger, "warning") as warn:
            self.assertIsNone(wb.create_socketio(mock.MagicMock()))
        warn.assert_called_once_with("flask-socketio not installed")

    def test_success_registers_handlers(self):
        import sys

        fake_mod = mock.MagicMock()
        fake_mod.SocketIO = _FakeSocketIO
        with mock.patch.dict(sys.modules, {"flask_socketio": fake_mod}):
            sio = wb.create_socketio("app")
        self.assertIsInstance(sio, _FakeSocketIO)
        self.assertEqual(sio.kwargs, {"cors_allowed_origins": "*"})
        self.assertEqual(set(sio.handlers), {"connect", "message"})

    def test_connect_and_message_handlers(self):
        import sys

        fake_mod = mock.MagicMock()
        fake_mod.SocketIO = _FakeSocketIO
        with mock.patch.dict(sys.modules, {"flask_socketio": fake_mod}):
            sio = wb.create_socketio("app")
        with mock.patch.object(wb.logger, "info") as info:
            sio.handlers["connect"]()
        info.assert_called_once_with("Client connected")
        sio.handlers["message"]({"text": "hi"})
        self.assertEqual(sio.emitted, [("reply", {"echo": {"text": "hi"}})])


class GetSocketioTests(unittest.TestCase):
    def setUp(self):
        wb._sio = None
        self.addCleanup(setattr, wb, "_sio", None)

    def test_none_without_app(self):
        self.assertIsNone(wb.get_socketio())
        self.assertIsNone(wb.get_socketio(app=None))

    def test_creates_with_app(self):
        sentinel = object()
        with mock.patch.object(wb, "create_socketio", return_value=sentinel) as create:
            self.assertIs(wb.get_socketio("app"), sentinel)
        create.assert_called_once_with("app")

    def test_cached_skips_creation(self):
        cached = object()
        wb._sio = cached
        with mock.patch.object(wb, "create_socketio") as create:
            self.assertIs(wb.get_socketio("app"), cached)
        create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
