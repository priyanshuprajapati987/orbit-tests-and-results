"""Deep tests for orbit/orbit/launcher/desktop_launch.py (Loop 50/1)."""
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent / "orbit" / "orbit" / "launcher" / "desktop_launch.py"


class DesktopLaunchTests(unittest.TestCase):
    def test_import_and_path_setup(self):
        import sys

        from orbit.launcher import desktop_launch as dl

        root = str(Path(dl.__file__).resolve().parent.parent.parent)
        self.assertIn(root, sys.path)
        self.assertTrue(callable(dl.main))
        self.assertEqual(Path(dl.ROOT), Path(root))

    def test_main_guard_exits_with_main_code(self):
        code = compile(SRC.read_text(encoding="utf-8"), str(SRC), "exec")
        fake_main = mock.MagicMock(return_value=7)
        glb = {"__name__": "__main__", "__file__": str(SRC)}
        with mock.patch("orbit.launch_desktop.main", fake_main):
            with self.assertRaises(SystemExit) as cm:
                exec(code, glb)
        self.assertEqual(cm.exception.code, 7)
        fake_main.assert_called_once()

    def test_import_only_does_not_exit(self):
        code = compile(SRC.read_text(encoding="utf-8"), str(SRC), "exec")
        glb = {"__name__": "not_main", "__file__": str(SRC)}
        exec(code, glb)  # no SystemExit
        self.assertIn("main", glb)


if __name__ == "__main__":
    unittest.main()
