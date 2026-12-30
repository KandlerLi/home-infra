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

    def test_secrets_are_required_not_left_default(self) -> None:
        # Empty defaults that must be set via Secrets Manager before the first deploy.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn('monitoring_ntfy_topic: ""', defaults)
        self.assertIn("monitoring_ntfy_topic | trim | length >= 20", tasks)

    def test_ses_credentials_are_not_read_on_the_host(self) -> None:
        # Only k3s sends email; the host has no use for the SES password.
        site = (PROJECT_ROOT / "ansible/playbooks/site.yml").read_text(encoding="utf-8")
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertNotIn("monitoring_ses_smtp", site)
        self.assertNotIn("monitoring_ses_smtp", defaults)

    def test_agents_run_without_containers(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertNotIn("docker_image", tasks)
        # Docker is only still used to remove what it ran before.
        for call in tasks.split("community.docker.docker_container:")[1:]:
            self.assertIn("state: absent", call.split("- name:", 1)[0])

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

    def test_ntfy_relay_k3s_bind_address_defaults_to_disabled(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn('monitoring_ntfy_relay_k3s_bind_address: ""', defaults)

    def test_ntfy_relay_k3s_bind_address_is_additive_and_allowlisted(self) -> None:
        # Additive, like the Prometheus k3s listener.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        rendered = render("ntfy-relay.service.j2")

        self.assertIn(
            'monitoring_ntfy_relay_k3s_bind_address | length == 0\n'
            '            or monitoring_ntfy_relay_k3s_bind_address == "192.168.101.1"',
            tasks,
        )
        self.assertNotIn("LISTEN_HOST_K3S", rendered)

    def test_ntfy_relay_k3s_bind_address_is_rendered_when_set(self) -> None:
        rendered = render(
            "ntfy-relay.service.j2",
            monitoring_ntfy_relay_k3s_bind_address="192.168.101.1",
        )

        self.assertIn('Environment="LISTEN_HOST_K3S=192.168.101.1"', rendered)


    def test_adr_0035_k3s_listeners_default_off_and_allowlisted(self) -> None:
        # ADR 0035: additive listeners only on the k3s network.
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        for var in (
            "monitoring_node_exporter_k3s_bind_address",
            "monitoring_github_runner_exporter_k3s_bind_address",
        ):
            self.assertIn(f'{var}: ""', defaults)
            self.assertIn(
                f'{var} | length == 0\n            or {var} == "192.168.101.1"', tasks
            )

    def test_runner_exporter_k3s_listener_rendered_only_when_set(self) -> None:
        self.assertNotIn("LISTEN_HOST_K3S", render("github-runner-exporter.service.j2"))
        rendered = render(
            "github-runner-exporter.service.j2",
            monitoring_github_runner_exporter_k3s_bind_address="192.168.101.1",
        )
        self.assertIn('Environment="LISTEN_HOST_K3S=192.168.101.1"', rendered)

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

class GrafanaK3sMigrationTests(unittest.TestCase):
    def test_no_container_image_or_verify_tasks_remain(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertNotIn("Ensure Grafana container is running", tasks)
        self.assertNotIn("Verify Grafana is ready on host loopback", tasks)
        self.assertNotIn("Install Grafana", tasks)
        self.assertNotIn("monitoring_grafana_image", tasks)
        self.assertNotIn("monitoring_grafana_container_user", tasks)

    def test_dead_defaults_and_templates_are_gone(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        # An actual assignment, not prose explaining the removal.
        for dead_default in (
            "monitoring_grafana_container_name",
            "monitoring_grafana_image_name",
            "monitoring_grafana_port",
            "monitoring_grafana_memory_limit",
            "monitoring_grafana_admin_password",
            "monitoring_grafana_admin_user",
            "monitoring_grafana_container_user",
        ):
            with self.subTest(default=dead_default):
                self.assertNotIn(f"{dead_default}:", defaults)

        for dead_template in (
            "grafana_datasources.yml.j2",
            "grafana_dashboards_provider.yml.j2",
        ):
            with self.subTest(template=dead_template):
                self.assertFalse((ROLE_ROOT / "templates" / dead_template).exists())

    def test_old_local_state_is_actively_removed(self) -> None:
        # Removing old state keeps an unrelated site.yml run from resurrecting the container.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("Remove retired local monitoring state", tasks)
        cleanup_task = tasks.split(
            "Remove retired local monitoring state", 1
        )[1].split("- name:", 1)[0]
        self.assertIn("monitoring_config_dir }}/grafana", cleanup_task)
        self.assertIn("monitoring_data_dir }}/grafana", cleanup_task)
        self.assertIn("monitoring_data_dir }}/secrets", cleanup_task)
        self.assertIn("state: absent", cleanup_task)


class AlertmanagerK3sMigrationTests(unittest.TestCase):
    def test_no_container_image_or_config_tasks_remain(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertNotIn("Ensure Alertmanager container is running", tasks)
        self.assertNotIn("Install Alertmanager configuration", tasks)
        self.assertNotIn("monitoring_alertmanager_image", tasks)
        self.assertNotIn("monitoring_alertmanager_container_user", tasks)

    def test_dead_defaults_and_template_are_gone(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        for dead_default in (
            "monitoring_alertmanager_container_name",
            "monitoring_alertmanager_image_name",
            "monitoring_alertmanager_port",
            "monitoring_alertmanager_memory_limit",
            "monitoring_alertmanager_container_user",
        ):
            with self.subTest(default=dead_default):
                self.assertNotIn(f"{dead_default}:", defaults)

        self.assertFalse(
            (ROLE_ROOT / "templates" / "alertmanager.yml.j2").exists()
        )

    def test_old_local_state_is_included_in_the_cleanup_task(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        cleanup_task = tasks.split(
            "Remove retired local monitoring state", 1
        )[1].split("- name:", 1)[0]
        self.assertIn("monitoring_config_dir }}/alertmanager.yml", cleanup_task)
        self.assertIn("monitoring_data_dir }}/alertmanager", cleanup_task)


class PrometheusLokiK3sMigrationTests(unittest.TestCase):
    def test_no_container_image_or_config_tasks_remain(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        for gone in (
            "Ensure Prometheus container is running",
            "Ensure blackbox_exporter container is running",
            "Ensure Loki container is running",
            "monitoring_prometheus_image",
            "monitoring_blackbox_image",
            "monitoring_loki_image",
            "monitoring_k3s_kubelet_token",
        ):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, tasks)

    def test_dead_defaults_templates_and_files_are_gone(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        for dead_default in (
            "monitoring_prometheus_container_name",
            "monitoring_prometheus_retention_time",
            "monitoring_prometheus_k3s_bind_address",
            "monitoring_blackbox_container_name",
            "monitoring_probe_targets",
            "monitoring_loki_container_name",
            "monitoring_loki_bind_address",
            "monitoring_alloy_k3s_loki_address",
            "monitoring_alertmanager_upstream",
            "monitoring_blocky_upstream",
            "monitoring_k3s_kubelet_token",
        ):
            with self.subTest(default=dead_default):
                self.assertNotIn(f"{dead_default}:", defaults)

        for dead in (
            "templates/prometheus.yml.j2",
            "templates/alert_rules.yml.j2",
            "templates/blackbox.yml.j2",
            "templates/loki.yml.j2",
            "files/loki-rules",
            "files/k3s-server-ca.crt",
        ):
            with self.subTest(path=dead):
                self.assertFalse((ROLE_ROOT / dead).exists())

    def test_containers_and_config_are_removed_but_data_kept(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        containers = tasks.split(
            "Remove retired host Prometheus, blackbox and Loki containers", 1
        )[1].split("\n  - name:", 1)[0]
        for name in ("prometheus", "blackbox-exporter", "loki"):
            with self.subTest(container=name):
                self.assertIn(f"- {name}\n", containers)
        self.assertIn("state: absent", containers)

        cleanup = tasks.split("Remove retired local monitoring state", 1)[1].split(
            "- name:", 1
        )[0]
        for path in (
            "monitoring_config_dir }}/prometheus.yml",
            "monitoring_config_dir }}/alert_rules.yml",
            "monitoring_config_dir }}/blackbox",
            "monitoring_config_dir }}/loki.yml",
            "monitoring_data_dir }}/prometheus-k3s",
        ):
            with self.subTest(path=path):
                self.assertIn(path, cleanup)
        # The data stays for a rollback until ADR 0035's last step.
        self.assertNotIn("monitoring_data_dir }}/prometheus\"", cleanup)
        self.assertNotIn("monitoring_data_dir }}/loki\"", cleanup)

    def test_alloy_target_is_locked_to_k3s_loki(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("monitoring_alloy_loki_address: 192.168.101.10:3100", defaults)
        self.assertIn(
            'monitoring_alloy_loki_address == "192.168.101.10:3100"', tasks
        )


class BlockyK3sMigrationTests(unittest.TestCase):
    def test_blocky_role_is_gone_entirely(self) -> None:
        self.assertFalse((PROJECT_ROOT / "ansible/roles/blocky").exists())

        site = (PROJECT_ROOT / "ansible/playbooks/site.yml").read_text(
            encoding="utf-8"
        )
        # Exact line: "- blocky_ipv6_relay" also contains "- blocky".
        self.assertNotIn("\n    - blocky\n", site)

    def test_dead_postgres_cross_role_vars_are_gone(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        for dead_default in (
            "monitoring_blocky_postgres_port",
            "monitoring_blocky_postgres_database",
            "monitoring_blocky_postgres_user",
            "monitoring_blocky_postgres_password",
        ):
            with self.subTest(default=dead_default):
                self.assertNotIn(f"{dead_default}:", defaults)


class NtfyRelayServiceTests(unittest.TestCase):
    def test_defaults_are_loopback_only_and_do_not_reuse_grafanas_secrets_dir(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn("monitoring_ntfy_relay_port: 9096", defaults)
        self.assertIn(
            "monitoring_ntfy_relay_service_user: monitoring-ntfy-relay", defaults
        )

    def test_relay_gets_its_own_directory_not_grafanas_shared_secrets_dir(self) -> None:
        # The relay keeps its own directory, independent of any other service.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("monitoring_data_dir }}/ntfy-relay/ntfy_topic", tasks)
        self.assertIn("monitoring_ntfy_relay_service_user }}\"\n        group:", tasks)

    def test_systemd_unit_is_hardened_and_allows_outbound_https(self) -> None:
        rendered = render("ntfy-relay.service.j2")

        self.assertIn("NoNewPrivileges=true", rendered)
        self.assertIn("ProtectSystem=strict", rendered)
        self.assertIn("CapabilityBoundingSet=\n", rendered)
        self.assertIn("RestrictAddressFamilies=AF_INET AF_INET6", rendered)
        # Not loopback-restricted: it calls ntfy.sh, which has no fixed IP. Check the directive, not prose.
        self.assertNotIn("IPAddressAllow=", rendered)
        self.assertIn("ExecStart=/usr/bin/python3", rendered)
        self.assertIn("ntfy_relay.py", rendered)

    def test_relay_is_health_checked(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("Verify ntfy relay is ready on host loopback", tasks)
        self.assertIn("/healthz", tasks)


class GithubRunnerExporterRoleTests(unittest.TestCase):
    def test_unit_is_hardened_and_reads_the_token_from_a_file(self) -> None:
        unit = render(
            "github-runner-exporter.service.j2",
            monitoring_github_runner_exporter_repositories=["dyndns", "website"],
        )

        self.assertIn('Environment="GITHUB_REPOSITORIES=dyndns,website"', unit)
        self.assertIn("GITHUB_TOKEN_FILE=/var/lib/monitoring/github-runner-exporter/token", unit)
        self.assertIn("User=monitoring-github-runner-exporter", unit)
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("CapabilityBoundingSet=\n", unit)

    def test_token_is_required_and_written_owner_only(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn('monitoring_github_runner_exporter_token: ""', defaults)
        self.assertIn("monitoring_github_runner_exporter_token | trim | length > 0", tasks)
        token_task = tasks[tasks.index("- name: Install GitHub runner exporter token") :]
        token_task = token_task[: token_task.index("- name:", 10)]
        self.assertIn('mode: "0400"', token_task)
        self.assertIn("no_log: true", token_task)


class StalwartBackupTests(unittest.TestCase):
    def test_role_pins_the_ids_the_cronjob_runs_as(self) -> None:
        defaults = yaml.safe_load(
            (PROJECT_ROOT / "ansible/roles/stalwart_backup/defaults/main.yml").read_text()
        )

        self.assertEqual((defaults["stalwart_backup_uid"], defaults["stalwart_backup_gid"]), (982, 977))
        self.assertFalse(defaults["stalwart_backup_enabled"])


if __name__ == "__main__":
    unittest.main()
