from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from workflow.tools.check_upstream_divergence import check_divergence


class TestUpstreamDivergence(unittest.TestCase):
    def test_detects_changed_watched_files_and_updates_pin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            upstream = root / "UpstreamRepo"
            upstream.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=upstream, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=upstream, check=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=upstream, check=True)
            (upstream / "src").mkdir()
            (upstream / "src" / "shared.h").write_text("// v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=upstream, check=True)
            subprocess.run(["git", "commit", "-m", "v1"], cwd=upstream, check=True, capture_output=True)
            sha1 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip()

            (upstream / "src" / "shared.h").write_text("// v2\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=upstream, check=True)
            subprocess.run(["git", "commit", "-m", "v2"], cwd=upstream, check=True, capture_output=True)
            sha2 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip()

            manifest = root / "watch.yaml"
            manifest.write_text(
                f"""
upstream_name: "UpstreamRepo"
pinned_commit: "{sha1}"
watched_paths:
  - "src/shared.h"
""",
                encoding="utf-8",
            )
            res = check_divergence(manifest, upstream_dir=upstream)
            self.assertTrue(res["diverged"])
            self.assertEqual(res["latest_commit"], sha2)
            self.assertIn("src/shared.h", res["changed_watched_paths"])

            # Update pin
            res_pin = check_divergence(manifest, update_pin=sha2)
            self.assertTrue(res_pin["updated"])
            self.assertIn(sha2, manifest.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
