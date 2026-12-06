from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/reboot_required"


def render_script(textfile_dir: str, flag: str) -> str:
    script = (ROLE_ROOT / "templates/reboot-required-textfile.sh.j2").read_text(encoding="utf-8")
    script = script.replace("{{ reboot_required_textfile_dir }}", textfile_dir)
    # Tests can't create /run/reboot-required; point the script at a temporary flag instead.
    return script.replace("/run/reboot-required", flag)


class RebootRequiredRoleTests(unittest.TestCase):
    def run_script(self, flag_exists: bool, state: Path, out: Path) -> str:
        flag = out.parent / "reboot-required"
        if flag_exists:
            flag.touch()
            os.utime(flag, (1795411963, 1795411963))
        elif flag.exists():
            flag.unlink()
        script = out.parent / "script.sh"
        script.write_text(render_script(str(out), str(flag)), encoding="utf-8")
        subprocess.run(
            ["bash", str(script)], check=True, env={**os.environ, "STATE_DIRECTORY": str(state)}
        )
        return (out / "reboot_required.prom").read_text(encoding="utf-8")

    def test_pending_reboot_keeps_its_first_sighting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "out").mkdir()
            (root / "state").mkdir()

            first = self.run_script(True, root / "state", root / "out")
            self.assertIn("node_reboot_required 1\n", first)
            self.assertIn("node_reboot_required_since_timestamp_seconds 1795411963\n", first)

            # A later kernel install touches the flag again; the first sighting stays.
            os.utime(root / "reboot-required", (1795999999, 1795999999))
            again = self.run_script(True, root / "state", root / "out")
            self.assertIn("node_reboot_required_since_timestamp_seconds 1795411963\n", again)

    def test_no_pending_reboot_clears_the_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "out").mkdir()
            (root / "state").mkdir()

            self.run_script(True, root / "state", root / "out")
            cleared = self.run_script(False, root / "state", root / "out")

            self.assertIn("node_reboot_required 0\n", cleared)
            self.assertNotIn("since_timestamp_seconds", cleared)
            self.assertFalse((root / "state/since").exists())
            self.assertEqual(sorted(p.name for p in (root / "out").iterdir()), ["reboot_required.prom"])

    def test_service_keeps_its_state_and_writes_only_the_textfile_dir(self) -> None:
        unit = (ROLE_ROOT / "templates/reboot-required-textfile.service.j2").read_text(
            encoding="utf-8"
        )

        self.assertIn("StateDirectory=reboot-required", unit)
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("ReadWritePaths={{ reboot_required_textfile_dir }}", unit)

    def test_applied_to_host_and_k3s_nodes(self) -> None:
        playbooks = PROJECT_ROOT / "ansible/playbooks"
        site = (playbooks / "site.yml").read_text(encoding="utf-8")
        k3s = (playbooks / "k3s.yml").read_text(encoding="utf-8")

        self.assertIn(
            '- role: reboot_required\n      reboot_required_textfile_dir: "{{ monitoring_backup_textfile_dir }}"',
            site,
        )
        self.assertLess(site.index("- monitoring\n"), site.index("- role: reboot_required"))
        play = k3s.split("hosts: k3s_nodes:k3s_agent_nodes:k3s_minecraft_nodes", 1)[1].split(
            "\n- name:", 1
        )[0]
        self.assertIn("role: reboot_required", play)

    def test_vm_textfile_dir_matches_the_node_exporter_daemonset(self) -> None:
        # k3s-bootstrap's DaemonSet reads it as /host/root + this path.
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertIn("reboot_required_textfile_dir: /var/lib/node-exporter-textfile", defaults)


if __name__ == "__main__":
    unittest.main()
