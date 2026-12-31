from __future__ import annotations

import unittest
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/libvirt_host"


class LibvirtHostRoleTests(unittest.TestCase):
    def test_packages_include_the_full_kvm_libvirt_toolchain(self) -> None:
        # Each package has a downstream consumer that breaks late without it.
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )

        for package in (
            "acl",
            "libvirt-clients",
            "libvirt-daemon-system",
            "python3-libvirt",
            "python3-lxml",
            "qemu-system-x86",
            "qemu-utils",
            "virtinst",
            "xorriso",
        ):
            self.assertIn(package, defaults)

    def test_vms_shut_down_in_parallel_without_restarting_libvirt_guests(
        self,
    ) -> None:
        # Restarting libvirt-guests would shut the running VMs down.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )

        task = tasks.split("Shut the VMs down in parallel at host shutdown", 1)[
            1
        ].split("- name:", 1)[0]
        self.assertIn("path: /etc/default/libvirt-guests", task)
        self.assertIn("regexp: '^#?PARALLEL_SHUTDOWN='", task)
        self.assertNotIn("libvirt-guests\n    state: restarted", tasks)
        self.assertIn("libvirt_host_parallel_shutdown: 2", defaults)

    def test_libvirtd_is_enabled_and_started(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        service_task = tasks.split("Ensure libvirt is enabled and running", 1)[1]
        self.assertIn("enabled: true", service_task)
        self.assertIn("state: started", service_task)

    def test_fails_fast_with_a_clear_message_when_kvm_is_unavailable(
        self,
    ) -> None:
        # Fail early with a clear message when virtualization is unavailable.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("path: /dev/kvm", tasks)
        self.assertIn("kvm_device.stat.exists", tasks)
        self.assertIn(
            "/dev/kvm does not exist. Hardware virtualization may be "
            "disabled\n      in the BIOS/UEFI or unsupported by the CPU.",
            tasks,
        )

    def test_qemu_user_and_group_are_verified_via_getent(self) -> None:
        # getent fails on its own when the key is missing.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("ansible.builtin.getent", tasks)
        self.assertIn("database: passwd", tasks)
        self.assertIn("database: group", tasks)
        self.assertIn(
            "libvirt_host_qemu_user: libvirt-qemu", defaults
        )
        self.assertIn("libvirt_host_qemu_group: kvm", defaults)

    def test_image_cache_directory_is_created(self) -> None:
        # The cloud-image cache directory, downloaded once.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "libvirt_host_image_cache_dir: /var/lib/libvirt/cloud-images",
            defaults,
        )
        create_dir_task = tasks.split("Create cloud image cache directory", 1)[1]
        self.assertIn("state: directory", create_dir_task)

    def test_only_used_by_k3s_yml_not_site_yml(self) -> None:
        # k3s_node is the only consumer left.
        site = (PROJECT_ROOT / "ansible/playbooks/site.yml").read_text(
            encoding="utf-8"
        )
        k3s_playbook = (
            PROJECT_ROOT / "ansible/playbooks/k3s.yml"
        ).read_text(encoding="utf-8")

        self.assertNotIn("libvirt_host", site)
        self.assertIn("libvirt_host", k3s_playbook)


class DefaultNetworkTests(unittest.TestCase):
    def test_removes_only_the_default_network_and_only_when_present(self) -> None:
        tasks = yaml.safe_load((ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8"))
        changing = {
            tuple(t["ansible.builtin.command"]["argv"]): t["when"]
            for t in tasks
            if "ansible.builtin.command" in t and "when" in t
        }

        self.assertEqual(
            changing,
            {
                ("virsh", "net-destroy", "default"):
                    "'default' in libvirt_host_active_networks.stdout_lines | map('trim')",
                ("virsh", "net-undefine", "default"):
                    "'default' in libvirt_host_defined_networks.stdout_lines | map('trim')",
            },
        )


if __name__ == "__main__":
    unittest.main()
