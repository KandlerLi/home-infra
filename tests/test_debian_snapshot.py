from __future__ import annotations

import re
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/debian_snapshot"


class DebianSnapshotRoleTests(unittest.TestCase):
    def test_timestamp_has_the_shape_renovate_matches(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertRegex(defaults, r"(?m)^debian_snapshot_timestamp: \d{8}T\d{6}Z$")

    def test_main_and_updates_come_from_the_snapshot(self) -> None:
        template = (ROLE_ROOT / "templates/debian.sources.j2").read_text(encoding="utf-8")
        snapshot, security = template.split("\n\n", 1)

        self.assertIn(
            "URIs: https://snapshot.debian.org/archive/debian/{{ debian_snapshot_timestamp }}/",
            snapshot,
        )
        self.assertIn(
            "Suites: {{ debian_snapshot_suite }} {{ debian_snapshot_suite }}-updates", snapshot
        )
        self.assertIn("Check-Valid-Until: no", snapshot)
        self.assertNotIn("snapshot.debian.org", security)

    def test_security_stays_on_the_live_archive(self) -> None:
        template = (ROLE_ROOT / "templates/debian.sources.j2").read_text(encoding="utf-8")
        security = template.split("\n\n", 1)[1]

        self.assertIn("URIs: https://deb.debian.org/debian-security/", security)
        self.assertIn("Suites: {{ debian_snapshot_suite }}-security", security)
        self.assertNotIn("Check-Valid-Until", security)

    def test_live_archive_sources_list_is_removed(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        removal = tasks.split("Remove the live-archive sources.list", 1)[1].split("- name:", 1)[0]
        self.assertIn("path: /etc/apt/sources.list\n", removal)
        self.assertIn("state: absent", removal)

    def test_upgrade_never_restarts_services_through_needrestart(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        upgrade = tasks.split("Upgrade every package to the snapshot's versions", 1)[1]
        self.assertIn("upgrade: full", upgrade)
        self.assertIn("update_cache: true", upgrade)
        self.assertIn("NEEDRESTART_MODE: l", upgrade)

    def test_applied_to_host_and_k3s_nodes_before_unattended_upgrades(self) -> None:
        playbooks = PROJECT_ROOT / "ansible/playbooks"
        site = (playbooks / "site.yml").read_text(encoding="utf-8")
        k3s = (playbooks / "k3s.yml").read_text(encoding="utf-8")

        self.assertLess(site.index("- debian_snapshot\n"), site.index("- unattended_upgrades\n"))
        play = k3s.split("hosts: k3s_nodes:k3s_agent_nodes:k3s_minecraft_nodes", 1)[1].split(
            "\n- name:", 1
        )[0]
        self.assertLess(
            play.index("role: debian_snapshot"), play.index("role: unattended_upgrades")
        )

    def test_diff_script_reads_the_pinned_timestamp(self) -> None:
        script = (PROJECT_ROOT / "scripts/debian-snapshot-diff.sh").read_text(encoding="utf-8")

        self.assertIn("ansible/roles/debian_snapshot/defaults/main.yml", script)
        self.assertIn("s/^debian_snapshot_timestamp: //p", script)
        self.assertTrue(re.search(r"apt-get -s full-upgrade", script))


if __name__ == "__main__":
    unittest.main()
