"""Deep tests for orbit/orbit/core/auth/guards.py (Loop 50/2)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core.auth import guards


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.ctx = self.app.test_request_context("/", headers={"Authorization": "Bearer abc"})
        self.ctx.push()

    def tearDown(self):
        self.ctx.pop()


class CurrentUserTests(Base):
    def test_from_g(self):
        from flask import g

        g.user_id = "u1"
        g.user_role = "admin"
        self.assertEqual(guards.current_user(), {"id": "u1", "role": "admin"})

    def test_from_g_role_defaults(self):
        from flask import g

        g.user_id = "u1"
        self.assertEqual(guards.current_user()["role"], "user")

    def test_from_bearer(self):
        with mock.patch("orbit.orbit.core.auth.tokens.decode",
                        return_value={"sub": "u2", "role": "admin"}) as dec:
            u = guards.current_user()
        self.assertEqual(u, {"id": "u2", "role": "admin"})
        dec.assert_called_once_with("abc", "access")

    def test_from_bearer_default_role(self):
        with mock.patch("orbit.orbit.core.auth.tokens.decode", return_value={"sub": "u2"}):
            self.assertEqual(guards.current_user(), {"id": "u2", "role": "user"})

    def test_bearer_case_insensitive_strips(self):
        self.ctx.pop()
        self.ctx = self.app.test_request_context("/", headers={"Authorization": "bEaReR xyz"})
        self.ctx.push()
        with mock.patch("orbit.orbit.core.auth.tokens.decode", return_value={"sub": "u"}) as dec:
            guards.current_user()
        dec.assert_called_once_with("xyz", "access")

    def test_no_header(self):
        self.ctx.pop()
        self.ctx = self.app.test_request_context("/")
        self.ctx.push()
        with mock.patch("orbit.orbit.core.auth.tokens.decode", return_value=None) as dec:
            self.assertEqual(guards.current_user(), {"id": "", "role": ""})
        dec.assert_called_once_with("", "access")

    def test_decode_raises(self):
        with mock.patch("orbit.orbit.core.auth.tokens.decode", side_effect=ValueError("bad")):
            self.assertEqual(guards.current_user(), {"id": "", "role": ""})

    def test_tokens_import_missing(self):
        import sys

        with mock.patch.dict(sys.modules, {"orbit.orbit.core.auth.tokens": None}):
            self.assertEqual(guards.current_user(), {"id": "", "role": ""})


class RequireAdminTests(Base):
    def _call(self, fn):
        res = fn()
        if isinstance(res, tuple):
            return res[0].get_json(), res[1]
        return res, 200

    def test_no_users_table_falls_through(self):
        @guards.require_admin
        def view():
            return {"ok": True}

        fake_session = mock.MagicMock()
        fake_session.query.return_value.count.return_value = 0
        fake_session.__enter__ = lambda s: fake_session
        fake_session.__exit__ = lambda *a: False
        with mock.patch("orbit.orbit.core.auth.store.get_session_factory",
                        return_value=lambda: fake_session):
            body, code = self._call(view)
        self.assertEqual(code, 200)
        self.assertEqual(body, {"ok": True})

    def test_db_unavailable_falls_through(self):
        @guards.require_admin
        def view():
            return {"ok": True}

        with mock.patch("orbit.orbit.core.auth.store.get_session_factory",
                        side_effect=RuntimeError("no db")):
            body, code = self._call(view)
        self.assertEqual(code, 200)

    def test_login_required(self):
        @guards.require_admin
        def view():
            return {"ok": True}

        fake_session = mock.MagicMock()
        fake_session.query.return_value.count.return_value = 3
        fake_session.__enter__ = lambda s: fake_session
        fake_session.__exit__ = lambda *a: False
        with mock.patch("orbit.orbit.core.auth.store.get_session_factory",
                        return_value=lambda: fake_session), \
                mock.patch.object(guards, "current_user", return_value={"id": "", "role": ""}):
            body, code = self._call(view)
        self.assertEqual(code, 401)
        self.assertEqual(body["error"], "login required")

    def test_admin_required(self):
        @guards.require_admin
        def view():
            return {"ok": True}

        fake_session = mock.MagicMock()
        fake_session.query.return_value.count.return_value = 3
        fake_session.__enter__ = lambda s: fake_session
        fake_session.__exit__ = lambda *a: False
        with mock.patch("orbit.orbit.core.auth.store.get_session_factory",
                        return_value=lambda: fake_session), \
                mock.patch.object(guards, "current_user", return_value={"id": "u", "role": "user"}):
            body, code = self._call(view)
        self.assertEqual(code, 403)
        self.assertEqual(body["error"], "admin required")

    def test_admin_allowed(self):
        @guards.require_admin
        def view(x, y=1):
            return {"x": x, "y": y}

        fake_session = mock.MagicMock()
        fake_session.query.return_value.count.return_value = 3
        fake_session.__enter__ = lambda s: fake_session
        fake_session.__exit__ = lambda *a: False
        with mock.patch("orbit.orbit.core.auth.store.get_session_factory",
                        return_value=lambda: fake_session), \
                mock.patch.object(guards, "current_user", return_value={"id": "u", "role": "admin"}):
            body, code = self._call(lambda: view(5, y=2))
        self.assertEqual(code, 200)
        self.assertEqual(body, {"x": 5, "y": 2})

    def test_preserves_name(self):
        @guards.require_admin
        def my_view():
            return "x"

        self.assertEqual(my_view.__name__, "my_view")


if __name__ == "__main__":
    unittest.main()
