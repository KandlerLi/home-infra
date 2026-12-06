from __future__ import annotations

import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/docker"


class DockerRoleTests(unittest.TestCase):
    def test_daemon_config_defaults_to_untouched_docker_defaults(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn("docker_daemon_config: {}", defaults)

    def test_daemon_config_file_is_only_installed_when_configured(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("dest: /etc/docker/daemon.json", tasks)
        self.assertIn("when: docker_daemon_config | length > 0", tasks)

    def test_daemon_config_override_is_removed_when_unconfigured(self) -> None:
        # Going back to {} must remove a previously installed override.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        removal_task = tasks.split(
            "Remove Docker daemon configuration override", 1
        )[1].split("- name:", 1)[0]
        self.assertIn("path: /etc/docker/daemon.json", removal_task)
        self.assertIn("state: absent", removal_task)
        self.assertIn("when: docker_daemon_config | length == 0", removal_task)

    def test_docker_restarts_when_daemon_config_changes_either_way(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        service_task = tasks.split(
            "Ensure Docker service is enabled and running", 1
        )[1]
        self.assertIn("docker_daemon_config_file.changed", service_task)
        self.assertIn("docker_daemon_config_removed.changed", service_task)

    def test_every_docker_package_is_pinned_to_an_exact_version(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        packages = defaults.split("docker_packages:\n", 1)[1].split("\n\n", 1)[0]
        lines = packages.splitlines()
        names = [line.split(":", 1)[0].strip() for line in lines]
        self.assertEqual(
            sorted(names),
            sorted(
                [
                    "docker-ce",
                    "docker-ce-cli",
                    "docker-ce-rootless-extras",
                    "containerd.io",
                    "docker-buildx-plugin",
                    "docker-compose-plugin",
                ]
            ),
        )
        for line in lines:
            # Renovate's regex manager matches exactly this shape.
            self.assertRegex(line, r'^  [a-z0-9.+-]+: "[^"]+~debian\.13~trixie"$')

    def test_pinned_packages_are_installed_and_held(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        install = tasks.split("Install the pinned Docker package versions", 1)[1].split(
            "- name:", 1
        )[0]
        self.assertIn("docker_packages.items() | map('join', '=')", install)
        self.assertIn("allow_change_held_packages: true", install)

        hold = tasks.split("Hold the Docker packages", 1)[1].split("- name:", 1)[0]
        self.assertIn("ansible.builtin.dpkg_selections:", hold)
        self.assertIn("selection: hold", hold)
        self.assertIn("docker_packages.keys()", hold)

    def test_homeserver_containers_get_a_fixed_dns_server(self) -> None:
        group_vars = (
            PROJECT_ROOT / "ansible/inventory/group_vars/all/main.yml"
        ).read_text(encoding="utf-8")

        config = group_vars.split("docker_daemon_config:", 1)[1].split("\n\n", 1)[0]
        self.assertIn("dns:", config)
        self.assertIn("- 192.168.178.1", config)


if __name__ == "__main__":
    unittest.main()
