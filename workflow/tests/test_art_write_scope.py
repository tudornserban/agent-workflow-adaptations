"""Contract tests for the mounted portfolio and project art scopes."""
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.tools.validate_handoff import _check_write_paths


class ArtScopeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = load_project_config(self.root, Path(__file__).resolve().parents[2])
        self.config["portfolio"].update(enabled=True, portfolio_checkout="mounted/studio")

    def errors(self, path, denied=None):
        errors = []
        _check_write_paths([path], "art-director", denied or [], self.config, "scope", errors)
        return errors

    def test_scopes(self):
        for strict in (True, False):
            self.config["flags"]["STRICT_ACCESS_CAN_WRITE"] = strict
            for path in ("docs/art/palette.md", "docs/asset-briefs/hero.md",
                         "mounted/studio/docs/art/style-guides/palette.md",
                         "mounted/studio/docs/assets/reuse-registry.yaml"):
                self.assertFalse(self.errors(path), path)
            for path in ("assets/hero.glb", "docs/assets/reuse-registry.yaml", "src/main.py",
                         "mounted/studio", "mounted/other/docs/art/style-guides/a.md",
                         "mounted/studio/docs/art/other.md", "mounted/studio/docs/art/style-guides-old",
                         "mounted/studio/docs/assets/reuse-registry.yaml.bak",
                         "mounted/studio/docs/assets/reuse-registry.yaml/child",
                         "mounted/studio/docs/art/style-guides/../foo", "mounted/studio/tools/run.py"):
                self.assertTrue(self.errors(path), path)
            self.assertTrue(self.errors("mounted/studio/docs/assets/reuse-registry.yaml",
                                        ["mounted/studio/docs/assets"]))

    def test_disabled(self):
        self.config["portfolio"]["enabled"] = False
        self.assertTrue(self.errors("mounted/studio/docs/assets/reuse-registry.yaml"))

    def test_link(self):
        folder = self.root / "docs/art"
        folder.mkdir(parents=True)
        try:
            (folder / "alias").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.assertTrue(self.errors("docs/art/alias/src/code.py"))

    def test_result_handoff(self):
        from workflow.tools.validate_handoff import validate_payload
        result = dict(handoff_schema="ResultHandoff", schema_version=2, feature_id="f",
                      run_id="r", state="IMPLEMENTING", from_role="art-director",
                      to_role="coordinator", created_at="2027-01-01T00:00:00Z",
                      status="success", summary="Updated reuse index",
                      files_modified=["mounted/studio/docs/assets/reuse-registry.yaml"],
                      commands_executed=[], assumptions=[])
        self.assertEqual(validate_payload(result, self.config), [])
        result["files_modified"] = ["mounted/studio/docs/assets/private.json"]
        self.assertTrue(any("write scope" in e for e in validate_payload(result, self.config)))
