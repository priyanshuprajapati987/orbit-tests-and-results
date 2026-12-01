"""Deep tests for orbit/orbit/core/initiative_engine.py (Loop 45/2)."""
import json, os, tempfile, unittest
from unittest import mock
from orbit.orbit.core import initiative_engine as ie

class SlugTests(unittest.TestCase):
    def test(self):
        self.assertEqual(ie._slug("Hello World!"), "hello-world")
        self.assertEqual(ie._slug(""), "note")
        self.assertEqual(ie._slug("!!!"), "note")
        self.assertEqual(ie._slug("a" * 50), "a" * 40)

class ParseTests(unittest.TestCase):
    def test_none(self):
        self.assertIsNone(ie.InitiativeEngine._parse(""))
        self.assertIsNone(ie.InitiativeEngine._parse(None))
        self.assertIsNone(ie.InitiativeEngine._parse("hello"))
    def test_note_titled(self):
        r = ie.InitiativeEngine._parse("save this as a note titled Foo: bar baz")
        self.assertEqual(r, {"kind": "note", "title": "Foo", "body": "bar baz"})
    def test_note_short(self):
        r = ie.InitiativeEngine._parse("note titled Title: body")
        self.assertEqual(r, {"kind": "note", "title": "Title", "body": "body"})
    def test_note_dash(self):
        r = ie.InitiativeEngine._parse("note: Title — body here")
        self.assertEqual(r, {"kind": "note", "title": "Title", "body": "body here"})
    def test_note_hyphen(self):
        r = ie.InitiativeEngine._parse("note: Title - body here")
        self.assertEqual(r, {"kind": "note", "title": "Title", "body": "body here"})
    def test_remember(self):
        r = ie.InitiativeEngine._parse("remember that the sky is blue.")
        self.assertEqual(r, {"kind": "memory", "title": "The Sky Is Blue", "body": "the sky is blue"})

class LoadSaveTests(unittest.TestCase):
    def _tmp(self):
        d = tempfile.mkdtemp()
        return os.path.join(d, "initiatives.json"), os.path.join(d, "notes")

    def test_load_missing(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertEqual(e.log(), [])
    def test_load_existing(self):
        store, notes = self._tmp()
        os.makedirs(os.path.dirname(store), exist_ok=True)
        with open(store, "w") as f:
            json.dump([{"id": "1", "title": "t"}], f)
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertEqual(len(e.log()), 1)
    def test_load_corrupt(self):
        store, notes = self._tmp()
        os.makedirs(os.path.dirname(store), exist_ok=True)
        with open(store, "w") as f:
            f.write("{bad")
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertEqual(e.log(), [])
    def test_load_non_list(self):
        store, notes = self._tmp()
        os.makedirs(os.path.dirname(store), exist_ok=True)
        with open(store, "w") as f:
            json.dump({"a": 1}, f)
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertEqual(e.log(), [])
    def test_save_failure(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        with mock.patch("builtins.open", side_effect=OSError("boom")):
            e._save()
        # no crash

class RunTests(unittest.TestCase):
    def _tmp(self):
        d = tempfile.mkdtemp()
        return os.path.join(d, "initiatives.json"), os.path.join(d, "notes")

    def test_no_intent(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertIsNone(e.run("hello world"))
    def test_empty(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertIsNone(e.run(""))
    def test_success(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        r = e.run("remember that the sky is blue")
        self.assertIsNotNone(r)
        self.assertEqual(r["kind"], "memory")
        self.assertEqual(r["title"], "The Sky Is Blue")
        self.assertTrue(os.path.exists(r["file_path"]))
        self.assertFalse(r["undone"])
        self.assertEqual(len(e.log()), 1)
    def test_write_failure(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        with mock.patch("builtins.open", side_effect=OSError("boom")):
            r = e.run("remember that x")
        self.assertIsNone(r)

class UndoTests(unittest.TestCase):
    def _tmp(self):
        d = tempfile.mkdtemp()
        return os.path.join(d, "initiatives.json"), os.path.join(d, "notes")

    def test_undo_success(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        a = e.run("remember that x")
        r = e.undo(a["id"])
        self.assertEqual(r, {"ok": True, "removed": True, "id": a["id"]})
        self.assertTrue(e.log()[0]["undone"])
    def test_undo_missing(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        self.assertEqual(e.undo("nope"), {"ok": False, "error": "action not found or already undone"})
    def test_undo_already(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        a = e.run("remember that x")
        e.undo(a["id"])
        self.assertEqual(e.undo(a["id"]), {"ok": False, "error": "action not found or already undone"})
    def test_undo_remove_fail(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        a = e.run("remember that x")
        with mock.patch("os.remove", side_effect=OSError("boom")), mock.patch.object(ie, "logger") as lg:
            r = e.undo(a["id"])
        self.assertEqual(r, {"ok": True, "removed": False, "id": a["id"]})
        lg.warning.assert_called()
    def test_undo_no_file(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        a = e.run("remember that x")
        os.remove(a["file_path"])
        r = e.undo(a["id"])
        self.assertEqual(r, {"ok": True, "removed": False, "id": a["id"]})

class LogResetTests(unittest.TestCase):
    def _tmp(self):
        d = tempfile.mkdtemp()
        return os.path.join(d, "initiatives.json"), os.path.join(d, "notes")

    def test_log(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        e.run("remember that a")
        e.run("remember that b")
        logs = e.log(limit=1)
        self.assertEqual(len(logs), 1)
    def test_reset(self):
        store, notes = self._tmp()
        e = ie.InitiativeEngine(store_path=store, notes_dir=notes)
        e.run("remember that a")
        e.reset()
        self.assertEqual(e.log(), [])

class SingletonTests(unittest.TestCase):
    def test(self):
        ie._engine = None
        a = ie.get_initiative_engine(); b = ie.get_initiative_engine()
        self.assertIs(a, b)
        ie._engine = None

if __name__ == "__main__":
    unittest.main()
