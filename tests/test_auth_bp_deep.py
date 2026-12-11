"""Deep tests for orbit/orbit/core/auth_bp.py (Loop 76/5)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import auth_bp as bp

SVC = "orbit.orbit.core.auth.service"
OAUTH = "orbit.orbit.core.auth.oauth"
TOKENS = "orbit.orbit.core.auth.tokens"

PAIR = {"access_token": "access", "refresh_token": "refresh", "user": {"id": "u1"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(bp.auth_bp)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        p = mock.patch(f"{SVC}.init_db_if_needed")
        p.start()
        self.addCleanup(p.stop)

    def cookies(self, resp):
        return resp.headers.getlist("Set-Cookie")


class SignupTests(Base):
    def test_success_sets_refresh_cookie(self):
        with mock.patch(f"{SVC}.signup", return_value={"user": {"id": "u1"}, "first_admin": True}), \
                mock.patch(f"{SVC}.login", return_value=dict(PAIR)):
            resp = self.client.post("/api/auth/signup", json={"email": "a@x.com"})
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["first_admin"])
        self.assertEqual(body["access_token"], "access")
        cookie = self.cookies(resp)[0]
        self.assertIn("orbit_refresh=refresh", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Path=/api/auth", cookie)

    def test_secure_cookie_when_env_enabled(self):
        with mock.patch.dict("os.environ", {"ORBIT_COOKIE_SECURE": "1"}), \
                mock.patch(f"{SVC}.signup", return_value={"user": {"id": "u1"}}), \
                mock.patch(f"{SVC}.login", return_value=dict(PAIR)):
            resp = self.client.post("/api/auth/signup", json={})
        self.assertTrue(any("Secure" in c for c in self.cookies(resp)))

    def test_duplicate_email_returns_409(self):
        with mock.patch(f"{SVC}.signup", return_value={"error": "email already registered"}):
            resp = self.client.post("/api/auth/signup", json={})
        self.assertEqual(resp.status_code, 409)

    def test_validation_error_returns_400(self):
        with mock.patch(f"{SVC}.signup", return_value={"error": "invalid email"}):
            resp = self.client.post("/api/auth/signup", json={})
        self.assertEqual(resp.status_code, 400)

    def test_login_failure_after_signup_returns_user_only(self):
        with mock.patch(f"{SVC}.signup", return_value={"user": {"id": "u1", "role": "user"}}), \
                mock.patch(f"{SVC}.login", return_value={"error": "boom"}):
            resp = self.client.post("/api/auth/signup", json={})
        self.assertEqual(resp.get_json(), {"ok": True, "user": {"id": "u1", "role": "user"}})

    def test_unexpected_error_returns_500(self):
        with mock.patch(f"{SVC}.signup", side_effect=RuntimeError("db gone")):
            resp = self.client.post("/api/auth/signup", json={})
        self.assertEqual(resp.status_code, 500)
        self.assertIn("db gone", resp.get_json()["error"])

    def test_missing_body_tolerated(self):
        with mock.patch(f"{SVC}.signup", return_value={"user": {"id": "u"}}) as sg, \
                mock.patch(f"{SVC}.login", return_value=dict(PAIR)):
            self.client.post("/api/auth/signup", data="not-json", content_type="text/plain")
        sg.assert_called_once_with("", "", "")


class LoginTests(Base):
    def test_success(self):
        with mock.patch(f"{SVC}.login", return_value=dict(PAIR)):
            resp = self.client.post("/api/auth/login", json={"email": "a@x.com"})
        self.assertEqual(resp.get_json()["ok"], True)

    def test_bad_credentials_401(self):
        with mock.patch(f"{SVC}.login", return_value={"error": "invalid credentials"}):
            resp = self.client.post("/api/auth/login", json={})
        self.assertEqual(resp.status_code, 401)
        self.assertIn("invalid credentials", resp.get_json()["error"])

    def test_unexpected_error_500(self):
        with mock.patch(f"{SVC}.login", side_effect=ValueError("bad hash")):
            resp = self.client.post("/api/auth/login", json={})
        self.assertEqual(resp.status_code, 500)


class RefreshTests(Base):
    def test_body_token_success(self):
        with mock.patch(f"{SVC}.refresh", return_value=dict(PAIR)) as rf:
            resp = self.client.post("/api/auth/refresh", json={"refresh_token": "old"})
        self.assertEqual(resp.status_code, 200)
        rf.assert_called_once_with("old")
        self.assertIn("orbit_refresh=refresh", self.cookies(resp)[0])

    def test_cookie_token_fallback(self):
        self.client.set_cookie("orbit_refresh", "cookietoken")
        with mock.patch(f"{SVC}.refresh", return_value=dict(PAIR)) as rf:
            self.client.post("/api/auth/refresh", json={})
        rf.assert_called_once_with("cookietoken")

    def test_missing_token_401(self):
        with mock.patch(f"{SVC}.refresh") as rf:
            resp = self.client.post("/api/auth/refresh", json={})
        self.assertEqual(resp.status_code, 401)
        rf.assert_not_called()

    def test_rejected_token_clears_cookie(self):
        with mock.patch(f"{SVC}.refresh", return_value={"error": "revoked"}):
            resp = self.client.post("/api/auth/refresh", json={"refresh_token": "dead"})
        self.assertEqual(resp.status_code, 401)
        cleared = [c for c in self.cookies(resp) if c.startswith("orbit_refresh=")]
        self.assertTrue(cleared)
        self.assertIn("Expires=Thu, 01 Jan 1970", cleared[0])

    def test_unexpected_error_500(self):
        with mock.patch(f"{SVC}.refresh", side_effect=RuntimeError("kaboom")):
            resp = self.client.post("/api/auth/refresh", json={"refresh_token": "t"})
        self.assertEqual(resp.status_code, 500)


class LogoutTests(Base):
    def test_body_token(self):
        with mock.patch(f"{SVC}.logout", return_value={"ok": True}) as lo:
            resp = self.client.post("/api/auth/logout", json={"refresh_token": "t"})
        self.assertEqual(resp.get_json(), {"ok": True})
        lo.assert_called_once_with("t")
        self.assertIn("orbit_refresh=;", self.cookies(resp)[0])

    def test_cookie_fallback(self):
        self.client.set_cookie("orbit_refresh", "cookietoken")
        with mock.patch(f"{SVC}.logout", return_value={"ok": True}) as lo:
            self.client.post("/api/auth/logout", json={})
        lo.assert_called_once_with("cookietoken")

    def test_unexpected_error_500(self):
        with mock.patch(f"{SVC}.logout", side_effect=RuntimeError("nope")):
            resp = self.client.post("/api/auth/logout", json={})
        self.assertEqual(resp.status_code, 500)


class MeTests(Base):
    def test_from_g_user_id(self):
        @self.app.before_request
        def _inject():
            from flask import g

            g.user_id = "u-from-g"

        with mock.patch(f"{SVC}.me", return_value={"ok": True, "user": {"id": "u-from-g"}}) as me:
            resp = self.client.get("/api/auth/me")
        self.assertEqual(resp.status_code, 200)
        me.assert_called_once_with("u-from-g")

    def test_bearer_decoded_when_g_empty(self):
        with mock.patch(f"{TOKENS}.decode", return_value={"sub": "u2"}) as dec, \
                mock.patch(f"{SVC}.me", return_value={"ok": True}):
            resp = self.client.get("/api/auth/me", headers={"Authorization": "Bearer token123"})
        self.assertEqual(resp.status_code, 200)
        dec.assert_called_once_with("token123", "access")

    def test_unauthorized_without_token(self):
        with mock.patch(f"{TOKENS}.decode", return_value=None):
            resp = self.client.get("/api/auth/me")
        self.assertEqual(resp.status_code, 401)

    def test_service_error_401(self):
        with mock.patch(f"{TOKENS}.decode", return_value={"sub": "u2"}), \
                mock.patch(f"{SVC}.me", return_value={"error": "user not found"}):
            resp = self.client.get("/api/auth/me")
        self.assertEqual(resp.status_code, 401)

    def test_unexpected_error_500(self):
        with mock.patch(f"{TOKENS}.decode", return_value={"sub": "u2"}), \
                mock.patch(f"{SVC}.me", side_effect=RuntimeError("boom")):
            resp = self.client.get("/api/auth/me")
        self.assertEqual(resp.status_code, 500)


class PasswordTests(Base):
    def test_request_always_ok(self):
        with mock.patch(f"{SVC}.request_reset", return_value={"ok": True, "mailed": False}) as rr:
            resp = self.client.post("/api/auth/password/request", json={"email": "a@x.com"})
        self.assertEqual(resp.get_json(), {"ok": True, "mailed": False})
        rr.assert_called_once_with("a@x.com")

    def test_request_unexpected_error_500(self):
        with mock.patch(f"{SVC}.request_reset", side_effect=RuntimeError("smtp")):
            resp = self.client.post("/api/auth/password/request", json={})
        self.assertEqual(resp.status_code, 500)

    def test_reset_success(self):
        with mock.patch(f"{SVC}.reset_confirm", return_value={"ok": True}) as rc:
            resp = self.client.post(
                "/api/auth/password/reset", json={"token": "t", "new_password": "p"}
            )
        self.assertEqual(resp.status_code, 200)
        rc.assert_called_once_with("t", "p")

    def test_reset_error_400(self):
        with mock.patch(f"{SVC}.reset_confirm", return_value={"error": "expired"}):
            resp = self.client.post("/api/auth/password/reset", json={})
        self.assertEqual(resp.status_code, 400)

    def test_reset_unexpected_error_500(self):
        with mock.patch(f"{SVC}.reset_confirm", side_effect=RuntimeError("x")):
            resp = self.client.post("/api/auth/password/reset", json={})
        self.assertEqual(resp.status_code, 500)


class OAuthStartTests(Base):
    def test_unknown_provider_400(self):
        resp = self.client.get("/api/auth/oauth/facebook/start")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "provider unavailable")

    def test_unconfigured_provider_400(self):
        with mock.patch(f"{OAUTH}.is_configured", return_value=False):
            resp = self.client.get("/api/auth/oauth/google/start")
        self.assertEqual(resp.status_code, 400)

    def test_authorize_url_none_400(self):
        with mock.patch(f"{OAUTH}.is_configured", return_value=True), \
                mock.patch(f"{OAUTH}.authorize_url", return_value=None):
            resp = self.client.get("/api/auth/oauth/github/start")
        self.assertEqual(resp.status_code, 400)

    def test_success_sets_verifier_cookie(self):
        with mock.patch.dict("os.environ", {"ORBIT_PUBLIC_URL": "https://orbit.example/"}), \
                mock.patch(f"{OAUTH}.is_configured", return_value=True), \
                mock.patch(f"{OAUTH}.authorize_url", return_value=("https://auth", "verif")):
            resp = self.client.get("/api/auth/oauth/google/start")
        self.assertEqual(resp.get_json(), {"url": "https://auth"})
        cookie = self.cookies(resp)[0]
        self.assertIn("orbit_oauth_google=verif", cookie)
        self.assertIn("Path=/api/auth", cookie)

    def test_secure_verifier_cookie(self):
        with mock.patch.dict("os.environ", {"ORBIT_COOKIE_SECURE": "1"}), \
                mock.patch(f"{OAUTH}.is_configured", return_value=True), \
                mock.patch(f"{OAUTH}.authorize_url", return_value=("https://auth", "v")):
            resp = self.client.get("/api/auth/oauth/google/start")
        self.assertIn("Secure", self.cookies(resp)[0])

    def test_unexpected_error_500(self):
        with mock.patch(f"{OAUTH}.is_configured", side_effect=RuntimeError("boom")):
            resp = self.client.get("/api/auth/oauth/google/start")
        self.assertEqual(resp.status_code, 500)


class OAuthCallbackTests(Base):
    def test_missing_code_400(self):
        with mock.patch(f"{OAUTH}.check_state", return_value={"ok": True}):
            resp = self.client.get("/api/auth/oauth/google/callback?state=s")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "invalid oauth state")

    def test_invalid_state_400(self):
        with mock.patch(f"{OAUTH}.check_state", return_value=None):
            resp = self.client.get("/api/auth/oauth/google/callback?code=c&state=s")
        self.assertEqual(resp.status_code, 400)

    def test_exchange_failure_400(self):
        with mock.patch(f"{OAUTH}.check_state", return_value={"ok": True}), \
                mock.patch(f"{OAUTH}.exchange", return_value=None):
            resp = self.client.get("/api/auth/oauth/google/callback?code=c&state=s")
        self.assertEqual(resp.get_json()["error"], "oauth exchange failed")

    def test_oauth_login_error_400(self):
        with mock.patch(f"{OAUTH}.check_state", return_value={"ok": True}), \
                mock.patch(f"{OAUTH}.exchange", return_value={"subject": "x"}), \
                mock.patch(f"{SVC}.oauth_login", return_value={"error": "nope"}):
            resp = self.client.get("/api/auth/oauth/google/callback?code=c&state=s")
        self.assertEqual(resp.status_code, 400)

    def test_success_json_uses_verifier_cookie(self):
        self.client.set_cookie("orbit_oauth_google", "verifier-cookie")
        with mock.patch(f"{OAUTH}.check_state", return_value={"ok": True}), \
                mock.patch(f"{OAUTH}.exchange", return_value={"subject": "x"}) as ex, \
                mock.patch(f"{SVC}.oauth_login", return_value=dict(PAIR)):
            resp = self.client.get("/api/auth/oauth/google/callback?code=c&state=s")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["access_token"], "access")
        self.assertEqual(ex.call_args.args[3], "verifier-cookie")
        self.assertTrue(any(c.startswith("orbit_oauth_google=;") for c in self.cookies(resp)))

    def test_success_html_redirects(self):
        with mock.patch(f"{OAUTH}.check_state", return_value={"ok": True}), \
                mock.patch(f"{OAUTH}.exchange", return_value={"subject": "x"}), \
                mock.patch(f"{SVC}.oauth_login", return_value=dict(PAIR)):
            resp = self.client.get(
                "/api/auth/oauth/github/callback?code=c&state=s", headers={"Accept": "text/html"}
            )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["Location"], "/")

    def test_unexpected_error_500(self):
        with mock.patch(f"{OAUTH}.check_state", side_effect=RuntimeError("boom")):
            resp = self.client.get("/api/auth/oauth/google/callback?code=c&state=s")
        self.assertEqual(resp.status_code, 500)


if __name__ == "__main__":
    unittest.main()
