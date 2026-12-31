from __future__ import annotations

import re
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/docker_removal"


class DockerRemovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

    def test_stops_before_purging_if_docker_still_holds_anything(self) -> None:
        self.assertLess(
            self.tasks.index("Stop if a container or volume is left"),
            self.tasks.index("Purge the packages"),
        )

    def test_never_deletes_a_whole_data_directory_of_the_agents(self) -> None:
        # /var/lib/monitoring itself still holds the relay's topic and the textfiles.
        paths = (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")

        self.assertNotRegex(paths, r"(?m)^  - /var/lib/monitoring/?$")
        self.assertNotIn("/mnt/", paths)

    def test_firewall_filter_drops_only_dockers_rules(self) -> None:
        pattern = re.search(r"docker='([^']+)'", self.tasks).group(1)

        for rule in (
            "-A FORWARD -j DOCKER-USER",
            "-A POSTROUTING -s 172.17.0.0/16 ! -o docker0 -j MASQUERADE",
            "-A PREROUTING -d 172.18.0.6/32 ! -i br-fe7e9491a57b -j DROP",
        ):
            self.assertRegex(rule, pattern)
        for rule in (
            ":FORWARD DROP [0:0]",
            "-A LIBVIRT_FWI -o virbr11 -j REJECT --reject-with icmp-port-unreachable",
            '-A FORWARD -d 192.168.101.10/32 -p tcp -m tcp --dport 443 -m comment --comment "k3s_ingress_forward: allow tcp -> 192.168.101.10:443" -j ACCEPT',
        ):
            self.assertNotRegex(rule, pattern)


if __name__ == "__main__":
    unittest.main()
