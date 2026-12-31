from __future__ import annotations

import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/monitoring"


def render(name: str, **overrides: object) -> str:
    env = Environment(loader=FileSystemLoader(str(ROLE_ROOT / "templates")))
    env.filters["bool"] = bool
    defaults = yaml.safe_load((ROLE_ROOT / "defaults/main.yml").read_text())
    ctx = {**defaults, **overrides}
    return env.get_template(name).render(**ctx)


class MonitoringRoleTests(unittest.TestCase):
    def test_defaults_are_opt_in_and_loopback_only(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn("monitoring_enabled: false", defaults)
        self.assertIn("monitoring_bind_address: 127.0.0.1", defaults)

    def test_node_exporter_never_listens_on_every_interface(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        # The package starts the service itself, so its arguments have to be there first.
        self.assertLess(
            tasks.index("Install node_exporter configuration"),
            tasks.index("- name: Install node_exporter\n"),
        )

        loopback_only = render("prometheus-node-exporter.default.j2")
        self.assertEqual(loopback_only.count("--web.listen-address="), 1)
        self.assertIn("--web.listen-address=127.0.0.1:9100", loopback_only)

        both = render(
            "prometheus-node-exporter.default.j2",
            monitoring_node_exporter_k3s_bind_address="192.168.101.1",
            monitoring_backup_textfile_dir="/var/lib/monitoring/node-exporter-textfile",
        )
        self.assertEqual(both.count("--web.listen-address="), 2)
        self.assertIn("--web.listen-address=192.168.101.1:9100", both)
        self.assertIn(
            "--collector.textfile.directory=/var/lib/monitoring/node-exporter-textfile",
            both,
        )

    def test_agents_retry_slowly_enough_to_outlast_the_boot(self) -> None:
        # 192.168.101.1 appears after boot; five restarts within 10 s would give up for good.
        for name in ("prometheus-node-exporter", "alloy"):
            with self.subTest(unit=name):
                self.assertIn("RestartSec=5s", render(f"{name}.override.conf.j2"))

    def test_agents_are_sandboxed(self) -> None:
        for name in ("prometheus-node-exporter", "alloy"):
            unit = render(f"{name}.override.conf.j2")
            for setting in (
                "NoNewPrivileges=true",
                "CapabilityBoundingSet=\n",
                "ProtectSystem=strict",
            ):
                with self.subTest(unit=name, setting=setting):
                    self.assertIn(setting, unit)

    def test_alloy_sees_only_the_journal_and_stays_on_loopback(self) -> None:
        unit = render("alloy.override.conf.j2")

        self.assertIn("TemporaryFileSystem=/var/log:ro", unit)
        self.assertIn("BindReadOnlyPaths=/var/log/journal", unit)
        # The package's own unit runs it as alloy; nothing here may change that.
        self.assertNotIn("User=", unit)
        self.assertIn(
            "--server.http.listen-addr=127.0.0.1:12345", render("alloy.default.j2")
        )

    def test_alloy_is_pinned_and_held(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        defaults = yaml.safe_load((ROLE_ROOT / "defaults/main.yml").read_text())

        self.assertRegex(defaults["monitoring_alloy_version"], r"^\d+\.\d+\.\d+-\d+$")
        self.assertIn('name: "alloy={{ monitoring_alloy_version }}"', tasks)
        self.assertIn("selection: hold", tasks)

    def test_alloy_pushes_the_journal_to_loki(self) -> None:
        rendered = render("alloy.alloy.j2", inventory_hostname="homeserver")

        self.assertIn('loki.source.journal "host"', rendered)
        self.assertIn('job = "host-journal", host = "homeserver"', rendered)
        self.assertIn('target_label  = "boot_id"', rendered)
        # k3s' Loki is the only destination since the host Loki is gone.
        self.assertEqual(rendered.count("url = "), 1)
        self.assertIn(
            'url = "http://192.168.101.10:3100/loki/api/v1/push"', rendered
        )

    def test_adr_0035_k3s_listeners_default_off_and_allowlisted(self) -> None:
        # ADR 0035: additive listeners only on the k3s network.
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        for var in (
            "monitoring_node_exporter_k3s_bind_address",
        ):
            self.assertIn(f'{var}: ""', defaults)
            self.assertIn(
                f'{var} | length == 0\n            or {var} == "192.168.101.1"', tasks
            )

    def test_backup_freshness_writes_atomically_into_the_textfile_dir(self) -> None:
        script = render(
            "backup-freshness.sh.j2",
            monitoring_backup_textfile_dir="/var/lib/monitoring/node-exporter-textfile",
        )
        self.assertIn("set -euo pipefail", script)
        self.assertIn('mv "$TMP" "$OUT"', script)
        self.assertIn('backup=\\"nextcloud-restic\\"', script)
        self.assertIn("stat -c %Y /var/lib/nextcloud-restic/last-success", script)
        # Unquoted, so the glob picks the newest world tarball.
        self.assertIn("stat -c %Y /mnt/red-hdd/minecraft-backup/*.tar.gz 2>", script)

        unit = render(
            "backup-freshness.service.j2",
            monitoring_backup_textfile_dir="/var/lib/monitoring/node-exporter-textfile",
            monitoring_backup_freshness_script="/usr/local/lib/monitoring/backup-freshness.sh",
        )
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("ReadWritePaths=/var/lib/monitoring/node-exporter-textfile", unit)
        self.assertIn("PrivateNetwork=true", unit)

    def test_alloy_target_is_locked_to_k3s_loki(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("monitoring_alloy_loki_address: 192.168.101.10:3100", defaults)
        self.assertIn(
            'monitoring_alloy_loki_address == "192.168.101.10:3100"', tasks
        )


if __name__ == "__main__":
    unittest.main()
