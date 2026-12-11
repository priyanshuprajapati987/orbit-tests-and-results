"""Deep tests for orbit/orbit/core/portkey_gateway.py (Loop 76/6)."""

import os
import sys
import types
import unittest
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import portkey_gateway as pg


def make_gateway(**env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PORTKEY_")}
    clean.update(env)
    with mock.patch.dict("os.environ", clean, clear=True), \
            mock.patch.object(pg, "PORTKEY_API_KEY", ""), \
            mock.patch.object(pg, "PORTKEY_GATEWAY_URL", ""), \
            mock.patch.object(pg, "PORTKEY_VIRTUAL_KEY", ""):
        return pg.PortkeyGateway()


class FakeCompletions:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def fake_client(responses):
    completions = FakeCompletions(responses)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def ok_response(content="hi", prompt=10, completion=5):
    usage = SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion)
    choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")
    return SimpleNamespace(choices=[choice], usage=usage)


class InitTests(unittest.TestCase):
    def test_defaults(self):
        gw = make_gateway()
        self.assertEqual(gw.api_key, "")
        self.assertEqual(gw.gateway_url, "http://127.0.0.1:8787")
        self.assertFalse(gw._available)
        self.assertEqual(gw.retry_attempts, 3)
        self.assertEqual(gw.timeout, 60)

    def test_env_overrides_and_trailing_slash(self):
        gw = make_gateway(
            PORTKEY_API_KEY="k",
            PORTKEY_GATEWAY_URL="http://gw.local:9999/",
            PORTKEY_VIRTUAL_KEY="vk",
        )
        self.assertEqual(gw.api_key, "k")
        self.assertEqual(gw.gateway_url, "http://gw.local:9999")
        self.assertEqual(gw.virtual_key, "vk")


class ClientTests(unittest.TestCase):
    def test_import_error_warns(self):
        gw = make_gateway()
        with mock.patch.dict(sys.modules, {"portkey_ai": None}), \
                mock.patch.object(pg.logger, "warning") as warn:
            self.assertIsNone(gw.client)
        warn.assert_called_once()

    def test_init_exception_logs(self):
        mod = types.ModuleType("portkey_ai")

        def boom(**kwargs):
            raise RuntimeError("bad init")

        mod.Portkey = boom
        gw = make_gateway(PORTKEY_API_KEY="k", PORTKEY_VIRTUAL_KEY="v")
        with mock.patch.dict(sys.modules, {"portkey_ai": mod}), \
                mock.patch.object(pg.logger, "error") as err:
            self.assertIsNone(gw.client)
        err.assert_called_once()

    def test_successful_build_passes_keys(self):
        mod = types.ModuleType("portkey_ai")
        captured = {}

        def build(**kwargs):
            captured.update(kwargs)
            return "client-sentinel"

        mod.Portkey = build
        gw = make_gateway(PORTKEY_API_KEY="k", PORTKEY_VIRTUAL_KEY="v")
        with mock.patch.dict(sys.modules, {"portkey_ai": mod}):
            self.assertEqual(gw.client, "client-sentinel")
            self.assertEqual(gw.client, "client-sentinel")  # cached
        self.assertEqual(captured["api_key"], "k")
        self.assertEqual(captured["virtual_key"], "v")
        self.assertEqual(captured["base_url"], "http://127.0.0.1:8787")

    def test_no_keys_omits_kwargs(self):
        mod = types.ModuleType("portkey_ai")
        captured = {}

        def build(**kwargs):
            captured.update(kwargs)
            return "c"

        mod.Portkey = build
        gw = make_gateway()
        with mock.patch.dict(sys.modules, {"portkey_ai": mod}):
            self.assertEqual(gw.client, "c")
        self.assertNotIn("api_key", captured)
        self.assertNotIn("virtual_key", captured)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway()

    def test_start_already_running(self):
        with mock.patch.object(self.gw, "_check_health", return_value=True), \
                mock.patch.object(self.gw, "_start_health_loop") as loop:
            result = self.gw.start()
        self.assertEqual(result, {"status": "ok", "message": "Already running"})
        self.assertTrue(self.gw._available)
        loop.assert_called_once()

    def test_start_auto_spawns(self):
        with mock.patch.object(self.gw, "_check_health", return_value=False), \
                mock.patch.object(self.gw, "_spawn_gateway") as spawn, \
                mock.patch.object(self.gw, "_start_health_loop"), \
                mock.patch.object(self.gw, "get_status", return_value={"status": "starting"}):
            result = self.gw.start(auto_start=True)
        self.assertEqual(result, {"status": "starting"})
        spawn.assert_called_once()

    def test_start_without_auto_start(self):
        with mock.patch.object(self.gw, "_check_health", return_value=False), \
                mock.patch.object(self.gw, "_spawn_gateway") as spawn, \
                mock.patch.object(self.gw, "_start_health_loop"):
            self.gw.start(auto_start=False)
        spawn.assert_not_called()

    def test_stop_joins_thread_and_terminates(self):
        thread = mock.Mock()
        thread.is_alive.return_value = True
        self.gw._health_thread = thread
        proc = mock.Mock()
        self.gw._gateway_process = proc
        self.gw._available = True
        self.gw._client = "x"
        result = self.gw.stop()
        self.assertEqual(result["message"], "Stopped")
        thread.join.assert_called_once_with(timeout=5)
        proc.terminate.assert_called_once()
        self.assertIsNone(self.gw._gateway_process)
        self.assertIsNone(self.gw._client)
        self.assertFalse(self.gw._available)

    def test_stop_falls_back_to_kill(self):
        proc = mock.Mock()
        proc.terminate.side_effect = RuntimeError("nope")
        self.gw._gateway_process = proc
        self.gw.stop()
        proc.kill.assert_called_once()

    def test_stop_logs_when_kill_fails(self):
        proc = mock.Mock()
        proc.terminate.side_effect = RuntimeError("nope")
        proc.kill.side_effect = RuntimeError("still nope")
        self.gw._gateway_process = proc
        with mock.patch.object(pg.logger, "exception") as exc:
            self.gw.stop()
        exc.assert_called_once()

    def test_stop_without_process(self):
        self.assertIsNone(self.gw._health_thread)
        self.assertEqual(self.gw.stop()["status"], "ok")


class SpawnTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway()

    def test_healthy_after_spawn(self):
        proc = mock.Mock()
        proc.poll.return_value = None
        with mock.patch.object(pg.subprocess, "Popen", return_value=proc), \
                mock.patch.object(self.gw, "_check_health", return_value=True):
            self.assertTrue(self.gw._spawn_gateway())
        self.assertTrue(self.gw._available)
        self.assertIs(self.gw._gateway_process, proc)

    def test_process_dies_immediately(self):
        proc = mock.Mock()
        proc.poll.return_value = 1
        with mock.patch.object(pg.subprocess, "Popen", side_effect=[proc, FileNotFoundError()]), \
                mock.patch.object(pg.time, "sleep"):
            self.assertFalse(self.gw._spawn_gateway())
        proc.terminate.assert_called_once()
        self.assertIsNone(self.gw._gateway_process)

    def test_never_healthy_then_cleanup_chain(self):
        proc = mock.Mock()
        proc.poll.return_value = None
        proc.terminate.side_effect = RuntimeError("busy")
        proc.kill.side_effect = RuntimeError("dead")
        with mock.patch.object(pg.subprocess, "Popen", side_effect=[proc, FileNotFoundError()]), \
                mock.patch.object(self.gw, "_check_health", return_value=False), \
                mock.patch.object(pg.time, "sleep"):
            self.assertFalse(self.gw._spawn_gateway())
        proc.kill.assert_called_once()

    def test_spawn_exception_is_warned(self):
        with mock.patch.object(pg.subprocess, "Popen", side_effect=OSError("denied")), \
                mock.patch.object(pg.logger, "warning") as warn:
            self.assertFalse(self.gw._spawn_gateway())
        self.assertEqual(warn.call_count, 2)

    def test_parse_url(self):
        self.gw.gateway_url = "https://gw.local:1234/"
        self.assertEqual(self.gw._parse_url(), ("gw.local", "1234"))
        self.gw.gateway_url = "http://plainhost"
        self.assertEqual(self.gw._parse_url(), ("plainhost", "8787"))


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway()

    def test_check_health_ok_and_down(self):
        with mock.patch("requests.get", return_value=mock.Mock(status_code=200)):
            self.assertTrue(self.gw._check_health())
        with mock.patch("requests.get", side_effect=RuntimeError("down")):
            self.assertFalse(self.gw._check_health())

    def test_is_available_refreshes_when_stale(self):
        self.gw._last_health = 0.0
        with mock.patch.object(self.gw, "_check_health", return_value=True):
            self.assertTrue(self.gw.is_available())

    def test_is_available_uses_cache(self):
        import time as _t

        self.gw._last_health = _t.time()
        self.gw._available = True
        with mock.patch.object(self.gw, "_check_health") as check:
            self.assertTrue(self.gw.is_available())
        check.assert_not_called()

    def test_start_health_loop_is_idempotent(self):
        thread = mock.Mock()
        thread.is_alive.return_value = True
        self.gw._health_thread = thread
        self.gw._start_health_loop()
        self.assertIs(self.gw._health_thread, thread)

    def test_start_health_loop_starts_thread(self):
        fake_thread = mock.Mock()
        with mock.patch.object(pg.threading, "Thread", return_value=fake_thread):
            self.gw._start_health_loop()
        fake_thread.start.assert_called_once()
        self.assertIs(self.gw._health_thread, fake_thread)

    def _run_one_health_iteration(self, check_value, initial):
        self.gw._available = initial
        self.gw._check_health = mock.Mock(return_value=check_value)
        self.gw._stop_health.wait = mock.Mock(
            side_effect=lambda timeout: self.gw._stop_health.set()
        )
        self.gw._health_loop()

    def test_health_loop_logs_transition(self):
        with mock.patch.object(pg.logger, "info") as info:
            self._run_one_health_iteration(True, False)
        info.assert_called_once()
        self.assertTrue(self.gw._available)

    def test_health_loop_skips_log_when_unchanged(self):
        with mock.patch.object(pg.logger, "info") as info:
            self._run_one_health_iteration(True, True)
        info.assert_not_called()


class StatusMetricsTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway()

    def test_status_with_live_process_pid(self):
        self.gw._gateway_process = mock.Mock(pid=4242, poll=lambda: None)
        self.gw._available = True
        self.gw.api_key = "k"
        self.gw.virtual_key = "v"
        status = self.gw.get_status()
        self.assertEqual(status["gateway_pid"], 4242)
        self.assertTrue(status["has_api_key"])
        self.assertTrue(status["has_virtual_key"])
        self.assertEqual(status["config"]["timeout_seconds"], 60)

    def test_status_dead_process_hides_pid(self):
        self.gw._gateway_process = mock.Mock(pid=1, poll=lambda: 0)
        self.assertIsNone(self.gw.get_status()["gateway_pid"])

    def test_status_without_process(self):
        self.assertIsNone(self.gw.get_status()["gateway_pid"])

    def test_metrics_and_log(self):
        self.gw._log(pg.LLMCallRecord(id="a", success=True, cost_usd=0.5))
        self.gw._log(pg.LLMCallRecord(id="b", success=False, cache_hit=True))
        metrics = self.gw.get_metrics()
        self.assertEqual(metrics["total_calls"], 2)
        self.assertEqual(metrics["total_errors"], 1)
        self.assertEqual(metrics["total_cache_hits"], 1)
        self.assertEqual(metrics["total_cost_usd"], 0.5)
        self.assertEqual(len(metrics["recent_calls"]), 2)

    def test_history_capped(self):
        self.gw._max_history = 2
        for i in range(4):
            self.gw._log(pg.LLMCallRecord(id=str(i)))
        self.assertEqual([r.id for r in self.gw._call_history], ["2", "3"])

    def test_reset_metrics(self):
        self.gw._log(pg.LLMCallRecord(id="a", success=False, cost_usd=1.0))
        result = self.gw.reset_metrics()
        self.assertEqual(result["total_calls"], 0)
        self.assertEqual(result["total_errors"], 0)
        self.assertEqual(self.gw._call_history, [])

    def test_config_template(self):
        tpl = self.gw.get_config_template()
        self.assertEqual(tpl["retry_attempts"], 3)
        self.assertEqual(tpl["fallback_chain"], self.gw._fallback_chain)


class ListModelsTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway(PORTKEY_API_KEY="k")

    def test_models_ok(self):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"data": [{"id": "openai/gpt"}, {"id": "anthropic/claude"}]}
        with mock.patch("requests.get", return_value=resp) as get:
            models = self.gw.list_models()
        self.assertEqual(len(models), 2)
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer k")

    def test_models_provider_filter(self):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"data": [{"id": "openai/gpt"}, {"id": "anthropic/claude"}]}
        with mock.patch("requests.get", return_value=resp):
            models = self.gw.list_models("openai")
        self.assertEqual(models, [{"id": "openai/gpt"}])

    def test_models_non_200_returns_empty(self):
        with mock.patch("requests.get", return_value=mock.Mock(status_code=500)):
            self.assertEqual(self.gw.list_models(), [])

    def test_models_exception_returns_empty(self):
        with mock.patch("requests.get", side_effect=RuntimeError("boom")), \
                mock.patch.object(pg.logger, "debug") as dbg:
            self.assertEqual(self.gw.list_models(), [])
        dbg.assert_called_once()

    def test_no_auth_header_without_key(self):
        gw = make_gateway()
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"data": []}
        with mock.patch("requests.get", return_value=resp) as get:
            gw.list_models()
        self.assertNotIn("Authorization", get.call_args.kwargs["headers"])


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway()

    def _availability(self, available):
        patcher = mock.patch.object(pg.PortkeyGateway, "is_available", return_value=available)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _client(self, value):
        patcher = mock.patch.object(
            pg.PortkeyGateway, "client", mock.PropertyMock(return_value=value)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_gateway_unavailable(self):
        self._availability(False)
        result = self.gw.generate([{"role": "user", "content": "hi"}])
        self.assertEqual(result["error"], "Gateway not available")

    def test_missing_client(self):
        self._availability(True)
        self._client(None)
        result = self.gw.generate([{"role": "user", "content": "hi"}])
        self.assertEqual(result["error"], "Gateway not available")

    def test_success_with_usage(self):
        self._availability(True)
        client, completions = fake_client([ok_response()])
        self._client(client)
        result = self.gw.generate(
            [{"role": "user", "content": "hi"}],
            model="gpt-4o-mini",
            config={"extra": True},
        )
        self.assertEqual(result["content"], "hi")
        self.assertEqual(result["model"], "gpt-4o-mini")
        self.assertEqual(result["usage"]["total_tokens"], 15)
        self.assertEqual(result["attempt"], 1)
        self.assertEqual(self.gw._total_calls, 1)
        self.assertGreater(result["cost_usd"], 0)
        self.assertEqual(completions.calls[0]["config"]["extra"], True)
        self.assertEqual(completions.calls[0]["temperature"], 0.0)

    def test_success_without_usage_or_choices(self):
        self._availability(True)
        resp = SimpleNamespace(choices=[], usage=None)
        client, _ = fake_client([resp])
        self._client(client)
        result = self.gw.generate([{"role": "user", "content": "x"}], temperature=0.7, max_tokens=5)
        self.assertEqual(result["content"], "")
        self.assertEqual(result["finish_reason"], "")
        self.assertEqual(result["usage"]["total_tokens"], 0)

    def test_fallback_to_second_model(self):
        self._availability(True)
        client, completions = fake_client([RuntimeError("model down"), ok_response("fallback")])
        self._client(client)
        with mock.patch.object(pg.time, "sleep") as sleep:
            result = self.gw.generate([{"role": "user", "content": "x"}])
        self.assertEqual(result["content"], "fallback")
        self.assertEqual(result["attempt"], 2)
        self.assertEqual(completions.calls[1]["model"], "claude-3-haiku")
        sleep.assert_called_once()

    def test_all_models_fail(self):
        self._availability(True)
        client, _ = fake_client([RuntimeError("boom")] * 10)
        self._client(client)
        with mock.patch.object(pg.time, "sleep"):
            result = self.gw.generate([{"role": "user", "content": "x"}], model="gpt-4o-mini")
        self.assertIn("All models failed", result["error"])
        self.assertEqual(self.gw._total_errors, 1)

    def test_generate_stream_unavailable(self):
        self._availability(False)
        self.assertEqual(list(self.gw.generate_stream([])), ["Error: Gateway not available"])

    def test_generate_stream_chunks(self):
        self._availability(True)

        def chunk(content, has_choice=True):
            if not has_choice:
                return SimpleNamespace(choices=[])
            return SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content=content))]
            )

        stream_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=mock.Mock(
                        return_value=[chunk("Hel"), chunk("lo"), chunk(None), chunk("x", False)]
                    )
                )
            )
        )
        self._client(stream_client)
        out = list(self.gw.generate_stream([{"role": "user", "content": "x"}], temperature=0.2))
        self.assertEqual(out, ["Hel", "lo"])
        self.assertEqual(self.gw._total_calls, 1)
        self.assertEqual(self.gw._call_history[-1].total_tokens, len("Hello") // 4)

    def test_generate_stream_error(self):
        self._availability(True)
        stream_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=mock.Mock(side_effect=RuntimeError("boom")))
            )
        )
        self._client(stream_client)
        out = list(self.gw.generate_stream([]))
        self.assertEqual(out, ["\n[Error: boom]"])
        self.assertEqual(self.gw._total_calls, 0)

    def test_calc_cost_default_model(self):
        cost = self.gw._calc_cost("unknown-model", 1000, 1000)
        self.assertAlmostEqual(cost, 0.001 + 0.002)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.gw = make_gateway()

    def test_update_config_allowed_keys(self):
        status = self.gw.update_config(
            {
                "retry_attempts": 5,
                "cache_mode": "semantic",
                "cache_ttl": 60,
                "timeout_seconds": 9,
            }
        )
        self.assertEqual(self.gw.retry_attempts, 5)
        self.assertEqual(self.gw.cache_mode, "semantic")
        self.assertEqual(self.gw.cache_ttl, 60)
        self.assertEqual(self.gw.timeout, 9)
        self.assertEqual(status["config"]["timeout_seconds"], 9)

    def test_update_config_temperature_clamped(self):
        self.gw.update_config({"temperature_default": 9})
        self.assertEqual(self.gw.temperature_default, 2.0)
        self.gw.update_config({"temperature_default": "0.5"})
        self.assertEqual(self.gw.temperature_default, 0.5)

    def test_update_config_invalid_temperature_ignored(self):
        self.gw.temperature_default = 0.3
        self.gw.update_config({"temperature_default": "hot"})
        self.assertEqual(self.gw.temperature_default, 0.3)

    def test_update_config_ignores_unknown(self):
        self.gw.update_config({"nope": 1})
        self.assertFalse(hasattr(self.gw, "nope"))


class SingletonTests(unittest.TestCase):
    def test_get_gateway_starts_once(self):
        fake = mock.Mock()
        with mock.patch.object(pg, "_gateway", None), \
                mock.patch.object(pg, "PortkeyGateway", return_value=fake):
            first = pg.get_gateway()
            self.assertIs(first, pg.get_gateway())
        fake.start.assert_called_once_with(auto_start=True)

    def test_reset_gateway_stops_and_clears(self):
        fake = mock.Mock()
        with mock.patch.object(pg, "_gateway", fake):
            pg.reset_gateway()
            self.assertIsNone(pg._gateway)
        fake.stop.assert_called_once()

    def test_reset_gateway_when_none(self):
        with mock.patch.object(pg, "_gateway", None):
            pg.reset_gateway()
            self.assertIsNone(pg._gateway)


if __name__ == "__main__":
    unittest.main()
