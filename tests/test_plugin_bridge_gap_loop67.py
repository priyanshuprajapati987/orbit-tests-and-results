"""Gap coverage for orbit/orbit/core/plugin_bridge.py (Loop 67/1)."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import plugin_bridge as pb


class PluginBridgeGapLoop67Tests(unittest.TestCase):
    def test_scan_directory_runtime_paths_import_fails_falls_back_to_cwd(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            storage = Path(td) / "bridge.json"
            bridge = pb.PluginBridge(storage_file=str(storage))

            plugins = Path(td) / "plugins"
            plugins.mkdir()
            (plugins / "p.py").write_text("x=1\n", encoding="utf-8")

            # force rom .runtime_paths import app_root to fail
            with mock.patch.dict("sys.modules", {"orbit.orbit.core.runtime_paths": None}):
                with mock.patch("pathlib.Path.cwd", return_value=Path(td)):
                    res = bridge.scan_directory("plugins")
            self.assertIn("p.py", res["discovered"])

    def test_scan_directory_removes_missing_tracked_file(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            storage = Path(td) / "bridge.json"
            bridge = pb.PluginBridge(storage_file=str(storage))
            plugins = Path(td) / "plugins"
            plugins.mkdir()
            # key must be contained by Path(directory) for removal branch
            bridge._file_hashes["plugins/ghost.py"] = "deadbeef"

            old = os.getcwd()
            os.chdir(td)
            try:
                res = bridge.scan_directory("plugins")
            finally:
                os.chdir(old)
            self.assertIn("plugins/ghost.py", res["removed"])
            self.assertNotIn("plugins/ghost.py", bridge._file_hashes)


if __name__ == "__main__":
    unittest.main()
