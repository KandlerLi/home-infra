from __future__ import annotations

import unittest
from pathlib import Path

import yaml

ANSIBLE = Path(__file__).resolve().parents[1] / "ansible"


def load(path: str):
    return yaml.safe_load((ANSIBLE / path).read_text(encoding="utf-8"))


class NfsAccountsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.accounts = load("roles/nfs_accounts/defaults/main.yml")["nfs_accounts"]

    def test_ids_match_what_the_pods_run_as(self) -> None:
        # k3s-apps hardcodes these; a changed id locks its Pod out of its directory.
        self.assertEqual(
            {a["name"]: (a["uid"], a["gid"]) for a in self.accounts},
            {
                "authelia-backup": (984, 979),
                "stalwart-backup": (982, 977),
                "vaultwarden-backup": (981, 976),
                "vikunja-backup": (974, 974),
                "tickbook-backup": (973, 973),
                "minecraft-backup": (980, 975),
                "paperless": (983, 978),
            },
        )

    def test_every_export_has_an_owner(self) -> None:
        exported = {e["path"] for e in load("inventory/group_vars/all/main.yml")["nfs_server_exports"]}
        owned = {d["path"] for a in self.accounts for d in a["dirs"]}
        nextcloud = {"/mnt/black-hdd/nextcloud", "/mnt/red-hdd/nextcloud-backup"}

        self.assertEqual(exported, owned | nextcloud)

    def test_runs_before_nfs_server(self) -> None:
        # exportfs -ra fails on an export whose directory doesn't exist.
        roles = load("playbooks/site.yml")[0]["roles"]

        self.assertLess(roles.index("nfs_accounts"), roles.index("nfs_server"))


if __name__ == "__main__":
    unittest.main()
