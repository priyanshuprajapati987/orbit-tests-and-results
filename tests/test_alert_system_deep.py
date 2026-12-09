"""Deep tests for orbit/orbit/core/alert_system.py (Loop 72)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from orbit.orbit.core.alert_system import AlertCategory, AlertSeverity

pytestmark = pytest.mark.unit


@pytest.fixture()
def asys(tmp_path, monkeypatch):
    import orbit.orbit.core.alert_system as mod

    monkeypatch.setattr(mod, "_alert_system", None)
    return mod


def _system(asys, tmp_path, name="alerts.json"):
    return asys.AlertSystem(storage_file=str(tmp_path / name))


class TestAlertDataclass:
    def test_defaults(self, asys):
        alert = asys.Alert("T", "M", asys.AlertSeverity.INFO, asys.AlertCategory.SYSTEM)
        assert alert.source == "system"
        assert alert.metadata == {}
        assert alert.read is False
        assert alert.acknowledged is False
        assert alert.id


class TestPersistence:
    def test_nested_storage_dir_created(self, asys, tmp_path):
        nested = tmp_path / "a" / "b" / "alerts.json"
        system = asys.AlertSystem(storage_file=str(nested))
        assert nested.parent.is_dir()
        assert system.alerts == []

    def test_load_valid_list(self, asys, tmp_path):
        path = tmp_path / "alerts.json"
        path.write_text(json.dumps([{"id": "1", "title": "old", "category": "system"}]), encoding="utf-8")
        system = asys.AlertSystem(storage_file=str(path))
        assert len(system.alerts) == 1

    def test_load_non_list_payload(self, asys, tmp_path):
        path = tmp_path / "alerts.json"
        path.write_text(json.dumps({"not": "a list"}), encoding="utf-8")
        system = asys.AlertSystem(storage_file=str(path))
        assert system.alerts == []

    def test_load_corrupt(self, asys, tmp_path):
        path = tmp_path / "alerts.json"
        path.write_text("{bad", encoding="utf-8")
        system = asys.AlertSystem(storage_file=str(path))
        assert system.alerts == []

    def test_save_failure_is_swallowed(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.storage_file = str(tmp_path)  # directory: replace onto it fails
        system.create_alert("T", "M")

    def test_default_rules_are_not_duplicated(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        assert len(system.rules) == 3
        system._create_default_rules()
        assert len(system.rules) == 3


class TestCreateAlert:
    def test_basic(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        alert = system.create_alert("Title", "Message", source="test", metadata={"k": "v"})
        assert alert.title == "Title"
        assert alert.metadata == {"k": "v"}
        assert len(system.alerts) == 1
        stored = system.alerts[0]
        assert stored["severity"] == "info"
        assert stored["category"] == "system"
        assert stored["read"] is False

    def test_string_severity_and_category_coercion(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        alert = system.create_alert("T", "M", severity="warning", category="security")
        assert alert.severity is asys.AlertSeverity.WARNING
        assert alert.category is asys.AlertCategory.SECURITY

    def test_unknown_strings_fall_back(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        alert = system.create_alert("T", "M", severity="nope", category="nope")
        assert alert.severity is asys.AlertSeverity.INFO
        assert alert.category is asys.AlertCategory.SYSTEM

    def test_suppressed_returns_none(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.suppress("Quiet", duration_minutes=10)
        assert system.create_alert("Quiet", "M") is None
        assert system.alerts == []

    def test_alert_cap(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.alerts = [{"id": "x"}] * 1000
        system.create_alert("T", "M")
        assert len(system.alerts) == 1000
        assert system.alerts[-1]["title"] == "T"


class TestHandlers:
    def test_category_and_all_handlers(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        seen = []
        system.register_handler("system", lambda a: seen.append(("cat", a.title)))
        system.register_handler("all", lambda a: seen.append(("all", a.title)))
        system.create_alert("T", "M")
        assert ("cat", "T") in seen
        assert ("all", "T") in seen

    def test_handler_exceptions_are_swallowed(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        called = []

        def boom(alert):
            raise RuntimeError("handler down")

        system.register_handler("system", boom)
        system.register_handler("all", boom)
        system.register_handler("system", lambda a: called.append(a.title))
        system.create_alert("T", "M")
        assert called == ["T"]

    def test_register_handler_appends(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.register_handler("custom", lambda a: None)
        system.register_handler("custom", lambda a: None)
        assert len(system.handlers["custom"]) == 2


class TestQueryAndMutate:
    def _seed(self, system):
        system.create_alert("Info", "m", severity=AlertSeverity.INFO, category=AlertCategory.SYSTEM)
        system.create_alert("Warn", "m", severity=AlertSeverity.WARNING, category=AlertCategory.SECURITY)
        system.create_alert("Err", "m", severity=AlertSeverity.ERROR, category=AlertCategory.SECURITY)

    def test_filters(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        self._seed(system)
        assert len(system.get_alerts()) == 3
        assert len(system.get_alerts(category="security")) == 2
        assert len(system.get_alerts(severity="info")) == 1
        assert len(system.get_alerts(limit=1)) == 1
        assert len(system.get_alerts(unread_only=True)) == 3

    def test_mark_read(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        self._seed(system)
        alert_id = system.alerts[0]["id"]
        system.mark_read(alert_id)
        assert system.get_alerts(unread_only=True)[0]["id"] != alert_id
        system.mark_read("missing")  # no-op

    def test_acknowledge(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        self._seed(system)
        alert_id = system.alerts[0]["id"]
        system.acknowledge(alert_id)
        stored = next(a for a in system.alerts if a["id"] == alert_id)
        assert stored["acknowledged"] is True
        assert stored["read"] is True
        system.acknowledge("missing")

    def test_add_rule(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        before = len(system.rules)
        system.add_rule("custom", "{x} > 1", "warning", "custom", "x is {x}")
        assert len(system.rules) == before + 1


class TestSafeEval:
    @pytest.mark.parametrize(
        "condition,expected",
        [
            ("5 > 3", True),
            ("1 > 2", False),
            ("1 == 1", True),
            ("1 != 2", True),
            ("5 >= 5", True),
            ("5 <= 4", False),
            ("True", True),
            ("0", False),
            ("x > 1", False),
            ("1 < 2 < 3", False),
            ("1 in [2]", False),
            ("not a condition", False),
            ("", False),
        ],
    )
    def test_conditions(self, asys, tmp_path, condition, expected):
        assert _system(asys, tmp_path)._safe_eval_condition(condition) is expected


class TestRules:
    def test_matching_rule_creates_alert(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.add_rule("cost_rule", "{cost} > 5", "warning", "resource", "cost {cost}")
        system.check_rules({"cost": 10})
        alerts = [a for a in system.get_alerts(category="resource") if a["title"] == "cost_rule"]
        assert len(alerts) == 1
        assert alerts[0]["message"] == "cost 10"

    def test_non_matching_rule(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.add_rule("cost_rule", "{cost} > 5", "warning", "resource", "cost {cost}")
        system.check_rules({"cost": 1})
        assert system.get_alerts(category="resource") == []

    def test_message_format_failure_falls_back(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.add_rule("bad_msg", "{cost} > 5", "warning", "resource", "missing {nope}")
        system.check_rules({"cost": 10})
        alert = next(a for a in system.get_alerts(category="resource") if a["title"] == "bad_msg")
        assert alert["message"] == "missing {nope}"

    def test_invalid_rule_severity_is_swallowed(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.add_rule("bad_sev", "{cost} > 5", "nope", "resource", "x")
        system.check_rules({"cost": 10})
        assert all(a["title"] != "bad_sev" for a in system.get_alerts(category="resource"))

    def test_string_context_values(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.add_rule("str_rule", "{mode} == 'abc'", "info", "custom", "mode {mode}")
        system.check_rules({"mode": "abc"})
        assert len(system.get_alerts(category="custom")) == 1


class TestSuppression:
    def test_suppressed(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.suppress("T", duration_minutes=10)
        assert system.is_suppressed("T") is True

    def test_expired_suppression_is_cleared(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.suppressed["T"] = datetime.now().timestamp() - 10
        assert system.is_suppressed("T") is False
        assert "T" not in system.suppressed

    def test_unknown_key(self, asys, tmp_path):
        assert _system(asys, tmp_path).is_suppressed("nope") is False


class TestStatistics:
    def test_counts(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        system.create_alert("A", "m", severity=asys.AlertSeverity.INFO)
        system.create_alert("B", "m", severity=asys.AlertSeverity.INFO)
        system.mark_read(system.alerts[0]["id"])
        system.acknowledge(system.alerts[1]["id"])
        stats = system.get_statistics()
        assert stats["total_alerts"] == 2
        assert stats["unread"] == 0
        assert stats["unacknowledged"] == 1
        assert stats["by_severity"] == {"info": 2}
        assert stats["by_category"] == {"system": 2}
        assert stats["rules_count"] == 3

    def test_empty(self, asys, tmp_path):
        stats = _system(asys, tmp_path).get_statistics()
        assert stats["total_alerts"] == 0
        assert stats["unread"] == 0


class TestCleanup:
    def test_clear_old_alerts(self, asys, tmp_path):
        system = _system(asys, tmp_path)
        old = (datetime.now() - timedelta(days=40)).isoformat()
        recent = datetime.now().isoformat()
        system.alerts = [
            {"id": "old", "timestamp": old},
            {"id": "recent", "timestamp": recent},
            {"id": "invalid", "timestamp": "not-a-date"},
            {"id": "missing"},
        ]
        system.clear_old_alerts(days=30)
        ids = {a["id"] for a in system.alerts}
        assert ids == {"recent", "invalid", "missing"}


class TestModuleHelpers:
    def test_wrappers_delegate_to_singleton(self, asys, tmp_path, monkeypatch):
        system = _system(asys, tmp_path)
        monkeypatch.setattr(asys, "get_alert_system", lambda: system)
        alert = asys.create_alert("T", "M")
        assert alert.title == "T"
        assert len(asys.get_alerts()) == 1
        assert asys.get_statistics()["total_alerts"] == 1

    def test_singleton(self, asys, tmp_path, monkeypatch):
        monkeypatch.setattr(asys, "data_dir", lambda: tmp_path)
        first = asys.get_alert_system()
        second = asys.get_alert_system()
        assert first is second
        assert isinstance(first, asys.AlertSystem)
