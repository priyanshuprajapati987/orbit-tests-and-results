"""Deep tests for orbit/orbit/core/agi3_bp.py (Loop 62/1)."""

import sys
import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import agi3_bp as ab


def _mod(name, **attrs):
    m = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(m, key, value)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(ab.agi3_bp)
        self.client = self.app.test_client()

    def _engine(self, modname, getter, service=None):
        service = service or mock.MagicMock()
        fake = _mod(modname, **{getter: lambda: service})
        patcher = mock.patch.dict(sys.modules, {modname: fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        return service


class HelperTests(Base):
    def test_ok_without_data(self):
        with self.app.app_context():
            body = ab._ok().get_json()
        self.assertEqual(body, {"ok": True})

    def test_ok_with_data_and_kwargs(self):
        with self.app.app_context():
            body = ab._ok({"a": 1}, extra=2).get_json()
        self.assertEqual(body, {"ok": True, "data": {"a": 1}, "extra": 2})

    def test_err(self):
        with self.app.app_context():
            resp, code = ab._err("bad")
        self.assertEqual(code, 400)
        self.assertEqual(resp.get_json(), {"ok": False, "error": "bad"})


class CreativityTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.creativity_engine", "get_creativity")

    def test_status(self):
        self.eng.get_stats.return_value = {"blends": 1}
        r = self.client.get("/api/agi/creativity/status")
        self.assertEqual(r.get_json(), {"blends": 1})

    def test_blend_missing_concepts(self):
        r = self.client.post("/api/agi/creativity/blend", json={"concept_a": "a"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "concept_a and concept_b required"})

    def test_blend_bad_body(self):
        r = self.client.post("/api/agi/creativity/blend", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_blend_ok(self):
        self.eng.blend.return_value = {"idea": "x"}
        r = self.client.post("/api/agi/creativity/blend", json={"concept_a": "a", "concept_b": "b"})
        self.assertEqual(r.get_json(), {"idea": "x"})
        self.eng.blend.assert_called_once_with("a", "b", "feature_merge")

    def test_blend_custom_strategy(self):
        self.eng.blend.return_value = {}
        r = self.client.post("/api/agi/creativity/blend", json={
            "concept_a": "a", "concept_b": "b", "strategy": "scamper",
        })
        self.assertEqual(r.status_code, 200)
        self.eng.blend.assert_called_once_with("a", "b", "scamper")

    def test_metaphor_missing(self):
        r = self.client.post("/api/agi/creativity/metaphor", json={})
        self.assertEqual(r.status_code, 400)

    def test_metaphor_ok(self):
        self.eng.generate_metaphor.return_value = {"metaphor": "m"}
        r = self.client.post("/api/agi/creativity/metaphor", json={"concept": "time", "target_domain": "music"})
        self.assertEqual(r.get_json(), {"metaphor": "m"})
        self.eng.generate_metaphor.assert_called_once_with("time", "music")

    def test_ideas_missing(self):
        r = self.client.post("/api/agi/creativity/ideas", json={})
        self.assertEqual(r.status_code, 400)

    def test_ideas_ok(self):
        self.eng.generate_idea.return_value = [{"idea": "i"}]
        r = self.client.post("/api/agi/creativity/ideas", json={"seed": "s", "n": 5})
        self.assertEqual(r.get_json(), [{"idea": "i"}])
        self.eng.generate_idea.assert_called_once_with("s", 5)

    def test_ideas_default_n(self):
        self.eng.generate_idea.return_value = []
        r = self.client.post("/api/agi/creativity/ideas", json={"seed": "s"})
        self.assertEqual(r.status_code, 200)
        self.eng.generate_idea.assert_called_once_with("s", 3)


class EthicsTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.ethical_reasoner", "get_ethical")

    def test_status(self):
        self.eng.get_stats.return_value = {"evals": 2}
        r = self.client.get("/api/agi/ethics/status")
        self.assertEqual(r.get_json(), {"evals": 2})

    def test_evaluate_missing(self):
        r = self.client.post("/api/agi/ethics/evaluate", json={})
        self.assertEqual(r.status_code, 400)

    def test_evaluate_ok(self):
        self.eng.evaluate.return_value = {"score": 0.9}
        r = self.client.post("/api/agi/ethics/evaluate", json={"action": "help", "context": "ctx"})
        self.assertEqual(r.get_json(), {"score": 0.9})
        self.eng.evaluate.assert_called_once_with("help", "ctx")

    def test_evaluate_default_context(self):
        self.eng.evaluate.return_value = {}
        r = self.client.post("/api/agi/ethics/evaluate", json={"action": "a"})
        self.assertEqual(r.status_code, 200)
        self.eng.evaluate.assert_called_once_with("a", "")

    def test_check_missing(self):
        r = self.client.post("/api/agi/ethics/check", json={})
        self.assertEqual(r.status_code, 400)

    def test_check_ok(self):
        self.eng.check_principles.return_value = {"ok": True}
        r = self.client.post("/api/agi/ethics/check", json={"text": "be kind"})
        self.assertEqual(r.get_json(), {"ok": True})
        self.eng.check_principles.assert_called_once_with("be kind")


class TemporalTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.temporal_reasoner", "get_temporal")

    def test_status(self):
        self.eng.get_stats.return_value = {"events": 3}
        r = self.client.get("/api/agi/temporal/status")
        self.assertEqual(r.get_json(), {"events": 3})

    def test_record_missing(self):
        r = self.client.post("/api/agi/temporal/record", json={})
        self.assertEqual(r.status_code, 400)

    def test_record_defaults(self):
        r = self.client.post("/api/agi/temporal/record", json={"event_type": "build"})
        self.assertEqual(r.get_json(), {"ok": True, "data": {"event_type": "build", "recorded": True}})
        self.eng.record_event.assert_called_once_with("build", {}, 0)

    def test_record_all_fields(self):
        r = self.client.post("/api/agi/temporal/record", json={
            "event_type": "build", "attributes": {"x": 1}, "duration_ms": 42,
        })
        self.assertEqual(r.status_code, 200)
        self.eng.record_event.assert_called_once_with("build", {"x": 1}, 42)

    def test_predict(self):
        self.eng.predict_next.return_value = [{"event_type": "build"}]
        r = self.client.post("/api/agi/temporal/predict", json={"recent_events": ["a"]})
        self.assertEqual(r.get_json(), [{"event_type": "build"}])
        self.eng.predict_next.assert_called_once_with(["a"])

    def test_predict_default_events(self):
        self.eng.predict_next.return_value = []
        r = self.client.post("/api/agi/temporal/predict", json={})
        self.assertEqual(r.status_code, 200)
        self.eng.predict_next.assert_called_once_with([])

    def test_trend_default_hours(self):
        self.eng.get_trend.return_value = {"counts": [1]}
        r = self.client.get("/api/agi/temporal/trend/build")
        self.assertEqual(r.get_json(), {"counts": [1]})
        self.eng.get_trend.assert_called_once_with("build", 24)

    def test_trend_custom_hours(self):
        self.eng.get_trend.return_value = {}
        r = self.client.get("/api/agi/temporal/trend/build?hours=6")
        self.assertEqual(r.status_code, 200)
        self.eng.get_trend.assert_called_once_with("build", 6)


class SocialTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.social_dynamics", "get_social")

    def test_status(self):
        self.eng.get_stats.return_value = {"people": 1}
        r = self.client.get("/api/agi/social/status")
        self.assertEqual(r.get_json(), {"people": 1})

    def test_person_missing(self):
        r = self.client.post("/api/agi/social/person", json={})
        self.assertEqual(r.status_code, 400)

    def test_person_added(self):
        person = types.SimpleNamespace(name="Ann", trust_level=0.7)
        self.eng.add_person.return_value = person
        r = self.client.post("/api/agi/social/person", json={"name": "Ann", "attributes": {"x": 1}})
        self.assertEqual(r.get_json(), {"name": "Ann", "trust": 0.7})
        self.eng.add_person.assert_called_once_with("Ann", {"x": 1})

    def test_person_default_attributes(self):
        self.eng.add_person.return_value = types.SimpleNamespace(name="B", trust_level=0.5)
        r = self.client.post("/api/agi/social/person", json={"name": "B"})
        self.assertEqual(r.status_code, 200)
        self.eng.add_person.assert_called_once_with("B", {})

    def test_interaction_missing(self):
        r = self.client.post("/api/agi/social/interaction", json={"person_a": "a"})
        self.assertEqual(r.status_code, 400)

    def test_interaction_ok(self):
        r = self.client.post("/api/agi/social/interaction", json={
            "person_a": "a", "person_b": "b", "type": "debate", "quality": 0.9,
        })
        self.assertEqual(r.get_json(), {"ok": True, "data": {"recorded": True}})
        self.eng.record_interaction.assert_called_once_with("a", "b", "debate", 0.9)

    def test_interaction_defaults(self):
        r = self.client.post("/api/agi/social/interaction", json={"person_a": "a", "person_b": "b"})
        self.assertEqual(r.status_code, 200)
        self.eng.record_interaction.assert_called_once_with("a", "b", "chat", 0.5)

    def test_influence(self):
        self.eng.get_influence_network.return_value = {"edges": []}
        r = self.client.get("/api/agi/social/influence")
        self.assertEqual(r.get_json(), {"edges": []})

    def test_person_context(self):
        self.eng.get_person_context.return_value = {"name": "a"}
        r = self.client.get("/api/agi/social/person/a")
        self.assertEqual(r.get_json(), {"name": "a"})
        self.eng.get_person_context.assert_called_once_with("a")


class NarrativeTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.narrative_engine", "get_narrative")

    def test_status(self):
        self.eng.get_stats.return_value = {"episodes": 2}
        r = self.client.get("/api/agi/narrative/status")
        self.assertEqual(r.get_json(), {"episodes": 2})

    def test_story_defaults(self):
        self.eng.generate_story.return_value = {"story": "s"}
        r = self.client.post("/api/agi/narrative/story", json={})
        self.assertEqual(r.get_json(), {"story": "s"})
        self.eng.generate_story.assert_called_once_with(
            protagonist="ORBIT", setting="", conflict="", genre="hero_journey", tone="inspirational",
        )

    def test_story_custom(self):
        self.eng.generate_story.return_value = {}
        r = self.client.post("/api/agi/narrative/story", json={
            "protagonist": "P", "setting": "S", "conflict": "C", "genre": "noir", "tone": "dark",
        })
        self.assertEqual(r.status_code, 200)
        self.eng.generate_story.assert_called_once_with(
            protagonist="P", setting="S", conflict="C", genre="noir", tone="dark",
        )

    def test_episode_missing(self):
        r = self.client.post("/api/agi/narrative/episode", json={})
        self.assertEqual(r.status_code, 400)

    def test_episode_ok(self):
        self.eng.record_episode.return_value = {"recorded": True}
        payload = {"title": "T", "body": "B"}
        r = self.client.post("/api/agi/narrative/episode", json=payload)
        self.assertEqual(r.get_json(), {"recorded": True})
        self.eng.record_episode.assert_called_once_with("T", payload)

    def test_episodes_default(self):
        self.eng.get_recent_episodes.return_value = []
        r = self.client.get("/api/agi/narrative/episodes")
        self.assertEqual(r.get_json(), [])
        self.eng.get_recent_episodes.assert_called_once_with(5)

    def test_episodes_custom(self):
        self.eng.get_recent_episodes.return_value = [{"title": "T"}]
        r = self.client.get("/api/agi/narrative/episodes?n=2")
        self.assertEqual(r.status_code, 200)
        self.eng.get_recent_episodes.assert_called_once_with(2)

    def test_context(self):
        self.eng.get_narrative_context.return_value = "ctx"
        r = self.client.get("/api/agi/narrative/context")
        self.assertEqual(r.get_json(), {"context": "ctx"})


if __name__ == "__main__":
    unittest.main()
