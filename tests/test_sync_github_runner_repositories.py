from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import tempfile

import yaml

from sync_github_runner_repositories import render_overlay, runner_repositories, sync_scale_sets


class RunnerRepositoriesTests(unittest.TestCase):
    def test_filters_to_runner_enabled_repositories_only(self) -> None:
        config = {
            "dyndns": {"action_variables": {}, "runner": True},
            "testing": {},
            "no-runner-flag": {"action_variables": {"FOO": "bar"}},
        }

        self.assertEqual(
            runner_repositories(config),
            [{"id": "dyndns", "repository": "dyndns"}],
        )

    def test_sorts_by_repository_name(self) -> None:
        config = {"zeta": {"runner": True}, "alpha": {"runner": True}}

        self.assertEqual(
            runner_repositories(config),
            [
                {"id": "alpha", "repository": "alpha"},
                {"id": "zeta", "repository": "zeta"},
            ],
        )

    def test_tolerates_null_entries(self) -> None:
        config = {"testing": None}

        self.assertEqual(runner_repositories(config), [])

    def test_overlay_sets_release_name_and_github_url(self) -> None:
        overlay = yaml.safe_load(render_overlay({"id": "stalwart-config", "repository": "stalwart-config"}))

        self.assertEqual(overlay["resources"], ["../base"])
        self.assertEqual(overlay["nameSuffix"], "-stalwart-config")
        ops = yaml.safe_load(overlay["patches"][0]["patch"])
        self.assertIn({"op": "replace", "path": "/spec/source/helm/releaseName", "value": "stalwart-config"}, ops)
        self.assertIn(
            {
                "op": "replace",
                "path": "/spec/source/helm/valuesObject/githubConfigUrl",
                "value": "https://github.com/KandlerLi/stalwart-config",
            },
            ops,
        )

    def test_sync_creates_missing_deletes_obsolete_and_keeps_hand_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "base").mkdir()
            (root / "kept").mkdir()
            (root / "kept" / "kustomization.yaml").write_text("# hand edited\n")
            (root / "gone").mkdir()
            (root / "gone" / "kustomization.yaml").write_text("x\n")

            created, deleted = sync_scale_sets(
                root, [{"id": "kept", "repository": "kept"}, {"id": "new", "repository": "new"}]
            )

            self.assertEqual((created, deleted), (["new"], ["gone"]))
            self.assertEqual((root / "kept" / "kustomization.yaml").read_text(), "# hand edited\n")
            self.assertTrue((root / "new" / "kustomization.yaml").exists())
            self.assertTrue((root / "base").is_dir())
            listing = yaml.safe_load((root / "kustomization.yaml").read_text())
            self.assertEqual(listing["resources"], ["kept", "new"])


if __name__ == "__main__":
    unittest.main()
