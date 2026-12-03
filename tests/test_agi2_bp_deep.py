"""Deep tests for orbit/orbit/core/agi2_bp.py (Loop 63/2)."""

import sys
import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import agi2_bp as ab


def _mod(name, **attrs):
    m = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(m, key, value)
    return m


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(ab.agi2_bp)
        self.client = self.app.test_client()

    def _engine(self, modname, getter):
        service = mock.MagicMock()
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


class CuriosityTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.curiosity_engine", "get_curiosity")

    def test_status(self):
        self.eng.get_stats.return_value = {"questions": 3}
        r = self.client.get("/api/agi/curiosity/status")
        self.assertEqual(r.get_json(), {"questions": 3})

    def test_questions_default_and_n(self):
        self.eng.get_top_questions.return_value = [Obj(question="why", topic="t", priority=2)]
        r = self.client.get("/api/agi/curiosity/questions")
        self.assertEqual(r.get_json(), [{"question": "why", "topic": "t", "priority": 2}])
        self.eng.get_top_questions.assert_called_with(5)
        self.client.get("/api/agi/curiosity/questions?n=2")
        self.eng.get_top_questions.assert_called_with(2)

    def test_explore_missing_fields(self):
        r = self.client.post("/api/agi/curiosity/explore", json={"topic": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "topic and finding required"})

    def test_explore_success(self):
        r = self.client.post(
            "/api/agi/curiosity/explore",
            json={"topic": "x", "finding": "y", "source": "web", "quality": 0.9},
        )
        self.assertEqual(r.get_json(), {"ok": True, "data": {"topic": "x", "recorded": True}})
        self.eng.record_exploration.assert_called_once_with("x", "y", "web", 0.9)

    def test_topics(self):
        self.eng.get_top_topics.return_value = [Obj(topic="t", interest_level=0.5, mention_count=4)]
        r = self.client.get("/api/agi/curiosity/topics")
        self.assertEqual(r.get_json(), [{"topic": "t", "interest": 0.5, "mentions": 4}])
        self.eng.get_top_topics.assert_called_once_with(10)

    def test_generate_missing_topic(self):
        r = self.client.post("/api/agi/curiosity/questions/generate", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "topic required"})

    def test_generate_success(self):
        self.eng.generate_questions.return_value = [Obj(question="q", priority=1)]
        r = self.client.post(
            "/api/agi/curiosity/questions/generate",
            json={"topic": "t", "context": "c", "n": 1},
        )
        self.assertEqual(r.get_json(), [{"question": "q", "priority": 1}])
        self.eng.generate_questions.assert_called_once_with("t", "c", 1)


class TheoryOfMindTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.theory_of_mind", "get_tom")

    def test_status(self):
        self.eng.get_stats.return_value = {"mood": "ok"}
        self.assertEqual(self.client.get("/api/agi/tom/status").get_json(), {"mood": "ok"})

    def test_analyze_missing(self):
        r = self.client.post("/api/agi/tom/analyze", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "message required"})

    def test_analyze_success(self):
        self.eng.analyze_message.return_value = {"emotion": "happy"}
        r = self.client.post("/api/agi/tom/analyze", json={"message": "hi"})
        self.assertEqual(r.get_json(), {"emotion": "happy"})

    def test_hints(self):
        self.eng.get_adaptation_hints.return_value = ["be brief"]
        self.assertEqual(self.client.get("/api/agi/tom/hints").get_json(), ["be brief"])

    def test_feedback_default(self):
        r = self.client.post("/api/agi/tom/feedback", json={})
        self.assertEqual(r.get_json(), {"ok": True, "data": {"satisfaction": 0.5}})
        self.eng.update_after_response.assert_called_once_with(0.5)

    def test_feedback_explicit(self):
        r = self.client.post("/api/agi/tom/feedback", json={"satisfaction": 0.9})
        self.assertEqual(r.get_json(), {"ok": True, "data": {"satisfaction": 0.9}})


class CausalTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.causal_reasoner", "get_causal")

    def test_status(self):
        self.eng.get_stats.return_value = {"links": 1}
        self.assertEqual(self.client.get("/api/agi/causal/status").get_json(), {"links": 1})

    def test_analyze_missing(self):
        r = self.client.post("/api/agi/causal/analyze", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "text required"})

    def test_analyze_success(self):
        self.eng.analyze.return_value = {"cause": "x"}
        self.assertEqual(self.client.post("/api/agi/causal/analyze", json={"text": "t"}).get_json(), {"cause": "x"})

    def test_root_cause_missing(self):
        r = self.client.post("/api/agi/causal/root-cause", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "symptom required"})

    def test_root_cause_success(self):
        self.eng.find_root_cause.return_value = {"root": "r"}
        r = self.client.post("/api/agi/causal/root-cause", json={"symptom": "s"})
        self.assertEqual(r.get_json(), {"root": "r"})

    def test_predict_missing(self):
        r = self.client.post("/api/agi/causal/predict", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "action required"})

    def test_predict_success(self):
        self.eng.predict_effects.return_value = [{"effect": "e"}]
        r = self.client.post("/api/agi/causal/predict", json={"action": "a", "depth": 2})
        self.assertEqual(r.get_json(), [{"effect": "e"}])
        self.eng.predict_effects.assert_called_once_with("a", 2)


class CounterfactualTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.counterfactual_engine", "get_counterfactual")

    def test_status(self):
        self.eng.get_stats.return_value = {"n": 0}
        self.assertEqual(self.client.get("/api/agi/counterfactual/status").get_json(), {"n": 0})

    def test_analyze_missing(self):
        r = self.client.post("/api/agi/counterfactual/analyze", json={"actual": "a"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "actual and what_if required"})

    def test_analyze_success(self):
        self.eng.analyze.return_value = {"delta": 1}
        r = self.client.post("/api/agi/counterfactual/analyze", json={"actual": "a", "what_if": "b"})
        self.assertEqual(r.get_json(), {"delta": 1})

    def test_alternatives_missing(self):
        r = self.client.post("/api/agi/counterfactual/alternatives", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "event required"})

    def test_alternatives_success(self):
        self.eng.generate_alternatives.return_value = ["alt"]
        r = self.client.post("/api/agi/counterfactual/alternatives", json={"event": "e", "n": 1})
        self.assertEqual(r.get_json(), ["alt"])
        self.eng.generate_alternatives.assert_called_once_with("e", 1)


class AnalogicalTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.analogical_thinker", "get_analogical")

    def test_status(self):
        self.eng.get_stats.return_value = {"n": 2}
        self.assertEqual(self.client.get("/api/agi/analogical/status").get_json(), {"n": 2})

    def test_find_missing(self):
        r = self.client.post("/api/agi/analogical/find", json={"source": "s"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "source and target required"})

    def test_find_success(self):
        self.eng.find_analogy.return_value = {"score": 0.8}
        r = self.client.post("/api/agi/analogical/find", json={"source": "s", "target": "t"})
        self.assertEqual(r.get_json(), {"score": 0.8})

    def test_explain_missing(self):
        r = self.client.post("/api/agi/analogical/explain", json={"concept": "c"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "concept and familiar_domain required"})

    def test_explain_success(self):
        self.eng.explain_by_analogy.return_value = "like a car"
        r = self.client.post(
            "/api/agi/analogical/explain",
            json={"concept": "c", "familiar_domain": "d"},
        )
        self.assertEqual(r.get_json(), {"explanation": "like a car"})

    def test_similar_missing(self):
        r = self.client.post("/api/agi/analogical/similar", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "problem required"})

    def test_similar_success(self):
        self.eng.find_similar_problem.return_value = {"s": 1}
        r = self.client.post(
            "/api/agi/analogical/similar",
            json={"problem": "p", "known_solutions": ["x"]},
        )
        self.assertEqual(r.get_json(), {"match": {"s": 1}})


class KnowledgeGraphTests(Base):
    def setUp(self):
        super().setUp()
        self.eng = self._engine("orbit.orbit.core.knowledge_graph", "get_knowledge")

    def test_status(self):
        self.eng.get_stats.return_value = {"entities": 2}
        self.assertEqual(self.client.get("/api/agi/knowledge/status").get_json(), {"entities": 2})

    def test_add_entity_missing(self):
        r = self.client.post("/api/agi/knowledge/entity", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "name required"})

    def test_add_entity_success(self):
        self.eng.add_entity.return_value = Obj(name="n", entity_type="concept")
        r = self.client.post("/api/agi/knowledge/entity", json={"name": "n"})
        self.assertEqual(r.get_json(), {"name": "n", "type": "concept"})
        self.eng.add_entity.assert_called_once_with("n", "concept", {}, "")

    def test_add_relation_missing(self):
        r = self.client.post("/api/agi/knowledge/relation", json={"subject": "s"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(
            r.get_json(),
            {"ok": False, "error": "subject, predicate, object required"},
        )

    def test_add_relation_success(self):
        self.eng.add_relation.return_value = Obj(subject="s", predicate="p", object="o")
        r = self.client.post(
            "/api/agi/knowledge/relation",
            json={"subject": "s", "predicate": "p", "object": "o"},
        )
        self.assertEqual(r.get_json(), {"subject": "s", "predicate": "p", "object": "o"})

    def test_path_missing(self):
        r = self.client.get("/api/agi/knowledge/path?from=a")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "from and to required"})

    def test_path_success(self):
        self.eng.find_path.return_value = ["a", "b"]
        r = self.client.get("/api/agi/knowledge/path?from=a&to=b")
        self.assertEqual(r.get_json(), {"path": ["a", "b"]})

    def test_neighbors_missing(self):
        r = self.client.get("/api/agi/knowledge/neighbors")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"ok": False, "error": "entity required"})

    def test_neighbors_success(self):
        self.eng.get_neighbors.return_value = ["n1"]
        r = self.client.get("/api/agi/knowledge/neighbors?entity=n")
        self.assertEqual(r.get_json(), ["n1"])

    def test_infer(self):
        self.eng.infer_relations.return_value = [{"a": 1}]
        self.assertEqual(self.client.get("/api/agi/knowledge/infer").get_json(), [{"a": 1}])


if __name__ == "__main__":
    unittest.main()
