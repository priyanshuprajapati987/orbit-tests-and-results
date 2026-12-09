"""Deep tests for orbit/orbit/core/anomaly_detector.py (Loop 72)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def adm(monkeypatch):
    import orbit.orbit.core.anomaly_detector as mod

    monkeypatch.setattr(mod, "_detector", None)
    return mod


def _detector(adm, tmp_path, name="anomaly.json", **kw):
    return adm.AnomalyDetector(storage_file=str(tmp_path / name), **kw)


def _baseline(adm, values):
    return adm.MetricBaseline(metric_name="m", values=list(values))


class TestPersistence:
    def test_missing_file(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        assert detector.get_stats()["total_baselines"] == 0

    def test_roundtrip(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=2, sensitivity=2.0)
        for _ in range(10):
            detector.record("m", 10)
        detector.record("m", 30)
        reloaded = _detector(adm, tmp_path, min_samples=2, sensitivity=2.0)
        assert reloaded.get_baselines()[0]["metric"] == "m"
        assert reloaded.get_stats()["total_anomalies"] >= 1

    def test_load_corrupt(self, adm, tmp_path):
        path = tmp_path / "anomaly.json"
        path.write_text("{bad", encoding="utf-8")
        detector = _detector(adm, tmp_path)
        assert detector.get_stats()["total_baselines"] == 0

    def test_load_caps_anomalies_at_200(self, adm, tmp_path):
        anomaly = {
            "anomaly_id": "a",
            "metric_name": "m",
            "value": 1.0,
            "expected_range": [0.0, 2.0],
            "severity": "low",
            "deviation_score": 2.0,
            "description": "d",
            "timestamp": 1.0,
            "acknowledged": False,
        }
        path = tmp_path / "anomaly.json"
        path.write_text(json.dumps({"baselines": {}, "anomalies": [anomaly] * 205}), encoding="utf-8")
        detector = _detector(adm, tmp_path)
        assert detector.get_stats()["total_anomalies"] == 200

    def test_save_failure_is_swallowed(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        detector._storage_file = tmp_path  # directory: replace onto it fails
        detector._save()

    def test_save_success(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        detector.record("m", 1.0)
        assert (tmp_path / "anomaly.json").exists()


class TestRecordValidation:
    def test_non_numeric_ignored(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        assert detector.record("m", "abc") is None
        assert detector.record("m", None) is None
        assert detector.get_baselines() == []

    def test_non_finite_ignored(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        assert detector.record("m", float("nan")) is None
        assert detector.record("m", float("inf")) is None
        assert detector.record("m", float("-inf")) is None

    def test_below_min_samples(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=10)
        for _ in range(5):
            assert detector.record("m", 10) is None
        assert detector.get_baselines()[0]["samples"] == 5

    def test_in_range_value_is_not_anomaly(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=2, sensitivity=3.0)
        detector.record("m", 10)
        detector.record("m", 12)
        assert detector.record("m", 11) is None

    def test_window_trim(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector._baselines["m"] = adm.MetricBaseline(metric_name="m", window_size=3)
        for value in (1, 2, 3, 4):
            detector.record("m", value)
        baseline = detector._baselines["m"]
        assert baseline.values == [2.0, 3.0, 4.0]
        assert baseline.mean == 3.0
        assert baseline.min_val == 2.0
        assert baseline.max_val == 4.0


class TestSeverity:
    def _detect(self, adm, tmp_path, factor):
        import statistics

        values = [0.0, 10.0] * 50
        detector = _detector(adm, tmp_path, min_samples=2, sensitivity=2.0)
        detector._baselines["m"] = _baseline(adm, values)
        mean, std = statistics.mean(values), statistics.stdev(values)
        anomaly = detector.record("m", mean + factor * std)
        assert anomaly is not None
        return anomaly

    @pytest.mark.parametrize(
        "factor",
        [2.2, 2.7, 3.3, 5.0],
    )
    def test_severity_matches_deviation(self, adm, tmp_path, factor):
        anomaly = self._detect(adm, tmp_path, factor)
        z = anomaly.deviation_score
        if z >= 4.0:
            expected = "critical"
        elif z >= 3.0:
            expected = "high"
        elif z >= 2.5:
            expected = "medium"
        else:
            expected = "low"
        assert anomaly.severity == expected
        assert anomaly.expected_range[0] < anomaly.expected_range[1]
        assert anomaly.anomaly_id

    def test_critical_outlier(self, adm, tmp_path):
        anomaly = self._detect(adm, tmp_path, 5.0)
        assert anomaly.severity == "critical"
        assert anomaly.deviation_score == 10.0 or anomaly.deviation_score > 4


class TestDeviation:
    def test_insufficient_samples(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=10)
        detector._baselines["m"] = _baseline(adm, [1, 2])
        assert detector._compute_deviation("m", 3) == (0.0, float("-inf"), float("inf"))

    def test_missing_baseline(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        assert detector._compute_deviation("nope", 3) == (0.0, float("-inf"), float("inf"))

    def test_zero_stddev_equal_mean(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector._baselines["m"] = _baseline(adm, [5.0, 5.0])
        detector._baselines["m"].mean = 5.0
        detector._baselines["m"].stddev = 0.0
        z, lower, upper = detector._compute_deviation("m", 5.0)
        assert z == 0.0
        assert lower == upper == 5.0

    def test_zero_stddev_different_value(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector._baselines["m"] = _baseline(adm, [5.0, 5.0])
        detector._baselines["m"].mean = 5.0
        detector._baselines["m"].stddev = 0.0
        z, _, _ = detector._compute_deviation("m", 6.0)
        assert z == 10.0

    def test_normal_z_score(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector._baselines["m"] = _baseline(adm, [4.0, 5.0, 6.0])
        detector._baselines["m"].mean = 5.0
        detector._baselines["m"].stddev = 1.0
        z, lower, upper = detector._compute_deviation("m", 7.0)
        assert z == 2.0
        assert (lower, upper) == (3.0, 7.0)

    def test_bad_mean_returns_fallback(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector._baselines["m"] = _baseline(adm, [5.0, 5.0])
        detector._baselines["m"].mean = 5.0
        detector._baselines["m"].stddev = None
        assert detector._compute_deviation("m", 7.0) == (0.0, 5.0, 5.0)

    def test_nan_and_inf_clamped(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector._baselines["m"] = _baseline(adm, [4.0, 6.0])
        detector._baselines["m"].mean = 5.0
        detector._baselines["m"].stddev = 1.0
        assert detector._compute_deviation("m", float("nan"))[0] == 10.0
        assert detector._compute_deviation("m", float("inf"))[0] == 10.0
        assert detector._compute_deviation("m", float("-inf"))[0] == 10.0


class TestAnomalyListAndBatch:
    def test_anomaly_cap(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=2, sensitivity=2.0)
        detector._baselines["m"] = _baseline(adm, [0.0, 10.0] * 50)
        detector._anomalies = [
            adm.Anomaly("a", "m", 1.0, (0.0, 2.0), "low", 2.0, "d") for _ in range(500)
        ]
        anomaly = detector.record("m", 30)
        assert anomaly is not None
        assert len(detector._anomalies) == 500

    def test_record_batch(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=2, sensitivity=2.0)
        detector._baselines["m"] = _baseline(adm, [0.0, 10.0] * 50)
        found = detector.record_batch({"m": 30, "other": 1.0})
        assert len(found) == 1
        assert found[0].metric_name == "m"

    def test_record_batch_ignores_invalid(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        assert detector.record_batch({"m": "bad"}) == []


class TestQuery:
    def _seed(self, detector, adm):
        detector._anomalies = [
            adm.Anomaly("low1", "m", 1.0, (0.0, 2.0), "low", 2.1, "d"),
            adm.Anomaly("high1", "m", 3.0, (0.0, 2.0), "high", 3.5, "d"),
            adm.Anomaly("high2", "m", 4.0, (0.0, 2.0), "high", 3.9, "d"),
        ]

    def test_filter_and_limit(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        self._seed(detector, adm)
        assert len(detector.get_anomalies()) == 3
        assert len(detector.get_anomalies(severity="high")) == 2
        assert len(detector.get_anomalies(limit=1)) == 1
        item = detector.get_anomalies()[0]
        assert item["anomaly_id"] == "low1"
        assert item["metric"] == "m"

    def test_acknowledge(self, adm, tmp_path):
        detector = _detector(adm, tmp_path)
        self._seed(detector, adm)
        assert detector.acknowledge("low1") is True
        assert detector.get_anomalies()[0]["acknowledged"] is True
        assert detector.acknowledge("missing") is False

    def test_get_baselines(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, min_samples=1)
        detector.record("m", 1.0)
        detector.record("m", 3.0)
        baseline = detector.get_baselines()[0]
        assert baseline["metric"] == "m"
        assert baseline["samples"] == 2
        assert baseline["min"] == 1.0
        assert baseline["max"] == 3.0

    def test_stats(self, adm, tmp_path):
        detector = _detector(adm, tmp_path, sensitivity=1.5)
        self._seed(detector, adm)
        stats = detector.get_stats()
        assert stats["total_anomalies"] == 3
        assert stats["by_severity"] == {"low": 1, "high": 2}
        assert stats["unacknowledged"] == 3
        assert stats["sensitivity"] == 1.5


class TestSingleton:
    def test_singleton(self, adm, monkeypatch):
        sentinel = object()
        monkeypatch.setattr(adm, "AnomalyDetector", lambda **kw: sentinel)
        assert adm.get_anomaly_detector() is sentinel
        assert adm.get_anomaly_detector() is sentinel
