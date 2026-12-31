from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLE_ROOT = PROJECT_ROOT / "ansible/roles/k3s_ingress_forward"


class K3sIngressForwardRoleTests(unittest.TestCase):
    def test_disabled_by_default(self) -> None:
        # Opt-in: enabling forwards real public traffic.
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("k3s_ingress_forward_enabled: false", defaults)

    def test_live_inventory_persists_it_enabled(self) -> None:
        # The flag must be persisted, or the next ordinary apply removes the rules.
        group_vars = (
            PROJECT_ROOT / "ansible/inventory/group_vars/all/main.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("k3s_ingress_forward_enabled: true", group_vars)

    def test_target_ip_is_pinned_and_validated(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn(
            "k3s_ingress_forward_target_ip: 192.168.101.10", defaults
        )
        self.assertIn(
            'k3s_ingress_forward_target_ip == "192.168.101.10"', tasks
        )

    def test_default_rules_forward_80_and_443(self) -> None:
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("public_port: 80", defaults)
        self.assertIn("public_port: 443", defaults)

    def test_default_rules_forward_dns_over_both_tcp_and_udp(self) -> None:
        # DNS needs both tcp and udp forwarded.
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )

        dns_rules = [
            rule
            for rule in defaults["k3s_ingress_forward_rules"]
            if rule["public_port"] == 53
        ]
        protocols = {rule["protocol"] for rule in dns_rules}
        self.assertEqual(protocols, {"tcp", "udp"})
        for rule in dns_rules:
            self.assertEqual(rule["target_port"], 53)

    def test_default_rules_forward_inbound_smtp_over_tcp(self) -> None:
        # Port 25 only: nothing else mail-related is public through this relay.
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )

        smtp_rules = [
            rule
            for rule in defaults["k3s_ingress_forward_rules"]
            if rule["public_port"] == 25
        ]
        self.assertEqual(len(smtp_rules), 1)
        self.assertEqual(smtp_rules[0]["target_port"], 25)
        self.assertEqual(smtp_rules[0]["protocol"], "tcp")

    def test_default_rules_forward_imaps_and_submissions_over_tcp(self) -> None:
        # TLS-only mail ports; plaintext 143/587 must never be forwarded.
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )
        rules = defaults["k3s_ingress_forward_rules"]

        for port in (993, 465):
            matching = [r for r in rules if r["public_port"] == port]
            self.assertEqual(len(matching), 1, port)
            self.assertEqual(matching[0]["target_port"], port)
            self.assertEqual(matching[0]["protocol"], "tcp")
        forwarded = {r["public_port"] for r in rules}
        self.assertFalse(forwarded & {143, 587})

    def test_default_rules_forward_minecraft_but_never_rcon(self) -> None:
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )
        rules = defaults["k3s_ingress_forward_rules"]

        # On k3s-node-3's node ports, matching k3s-apps' minecraft-svc (ADR 0036).
        for port, protocol, node_port in (
            (25565, "tcp", 30565),
            (19132, "udp", 31932),
            (19132, "tcp", 31933),
        ):
            matching = [
                r for r in rules if r["public_port"] == port and r["protocol"] == protocol
            ]
            self.assertEqual(len(matching), 1, (port, protocol))
            self.assertEqual(matching[0]["target_port"], node_port)
            self.assertEqual(matching[0]["target_ip"], "192.168.101.12")
        self.assertNotIn(25575, {r["public_port"] for r in rules})

    def test_only_the_robot_rule_matches_another_address(self) -> None:
        # The robot vacuum refuses private addresses (ADR 0043); HTTPS to Traefik only.
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )

        self.assertEqual(defaults["k3s_ingress_forward_robot_ip"], "203.0.113.10")
        self.assertEqual(
            [r for r in defaults["k3s_ingress_forward_rules"] if "destination" in r],
            [
                {
                    "public_port": 443,
                    "target_port": 443,
                    "destination": "{{ k3s_ingress_forward_robot_ip }}",
                }
            ],
        )

    def test_return_path_touches_only_answers_from_the_robot_address(self) -> None:
        # A wider match would send every LAN client's answers through the FRITZ!Box.
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )
        rule = defaults["k3s_ingress_forward_return_mark_rule"]

        self.assertIn("-i {{ k3s_ingress_forward_target_bridge }}", rule)
        self.assertIn("--ctorigdst {{ k3s_ingress_forward_robot_ip }}", rule)
        self.assertIn("--ctdir REPLY", rule)

    def test_return_path_is_removed_when_switched_off(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        unit = (ROLE_ROOT / "templates/robot-return-path.service.j2").read_text(
            encoding="utf-8"
        )

        self.assertIn("'stopped' if not k3s_ingress_forward_return_path_on", tasks)
        self.assertIn("k3s_ingress_forward_robot_return_path | bool", tasks)
        for removal in ("iptables -w -t mangle -D", "ip rule del", "ip route flush"):
            self.assertIn(f"ExecStop=-/usr/sbin/{removal}", unit)

    def test_only_minecraft_rules_leave_node1(self) -> None:
        defaults = yaml.safe_load(
            (ROLE_ROOT / "defaults/main.yml").read_text(encoding="utf-8")
        )
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertEqual(
            defaults["k3s_ingress_forward_allowed_target_ips"],
            ["192.168.101.10", "192.168.101.12"],
        )
        self.assertIn("difference(k3s_ingress_forward_allowed_target_ips)", tasks)
        off_node1 = {
            r["public_port"]
            for r in defaults["k3s_ingress_forward_rules"]
            if r.get("target_ip", "192.168.101.10") != "192.168.101.10"
        }
        self.assertEqual(off_node1, {25565, 19132})

    def test_forward_accept_rule_is_inserted_ahead_of_libvirt(
        self,
    ) -> None:
        # libvirt's chain rejects new inbound connections, so the accept rule goes first.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        accept_task = tasks.split(
            "Allow forwarded ingress traffic to reach k3s", 1
        )[1]
        self.assertIn("action: insert", accept_task)
        self.assertIn("rule_num: 1", accept_task)
        self.assertIn("chain: FORWARD", accept_task)

    def test_forward_policy_is_drop_and_persisted(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("    chain: FORWARD\n    policy: DROP\n", tasks)
        self.assertIn("k3s_ingress_forward_policy_result is changed", tasks)

    def test_dnat_rule_targets_prerouting_nat_table(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        dnat_task = tasks.split(
            "Relay ingress traffic to k3s via DNAT", 1
        )[1]
        self.assertIn("table: nat", dnat_task)
        self.assertIn("chain: PREROUTING", dnat_task)
        self.assertIn("jump: DNAT", dnat_task)

    def test_dnat_rule_excludes_traffic_from_the_k3s_bridge_itself(
        self,
    ) -> None:
        # Without the exclusion, the VM's own outbound 80/443 traffic gets hairpinned back to it.
        defaults = (ROLE_ROOT / "defaults/main.yml").read_text(
            encoding="utf-8"
        )
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn(
            "k3s_ingress_forward_target_bridge: virbr11", defaults
        )
        dnat_task = tasks.split(
            "Relay ingress traffic to k3s via DNAT", 1
        )[1]
        self.assertIn(
            'in_interface: "!{{ k3s_ingress_forward_target_bridge }}"',
            dnat_task,
        )

    def test_dnat_rule_is_restricted_to_this_hosts_own_address(self) -> None:
        # Without a destination filter, the rule also caught this host's own outbound traffic.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        dnat_task = tasks.split(
            "Relay ingress traffic to k3s via DNAT", 1
        )[1]
        # A rule's own destination is limited to the robot vacuum's address by the role's assert (ADR 0043).
        self.assertIn(
            'destination: "{{ item.destination | default(ansible_host) }}"', dnat_task
        )
        self.assertIn(
            "difference([ansible_host, k3s_ingress_forward_robot_ip])", tasks
        )

    def test_rule_protocol_defaults_to_tcp_but_is_overridable(self) -> None:
        # DNS needs tcp and udp on one port, so protocol is per rule.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("item.protocol | default('tcp')", tasks)

    def test_enabled_flag_is_a_real_toggle_not_just_a_skip_guard(
        self,
    ) -> None:
        # Disabling must remove the rules again.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn(
            "state: \"{{ 'present' if (k3s_ingress_forward_enabled | bool) "
            "else 'absent' }}\"",
            tasks,
        )

    def test_enabled_flag_is_bool_filtered_everywhere_its_evaluated(
        self,
    ) -> None:
        # -e passes a string; an unfiltered Jinja if would treat "false" as true.
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        occurrences = tasks.count("k3s_ingress_forward_enabled")
        bool_filtered = tasks.count("k3s_ingress_forward_enabled | bool")
        self.assertEqual(occurrences, bool_filtered)

    def test_iptables_persistent_prompts_are_preseeded(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertIn("ansible.builtin.debconf", tasks)
        self.assertIn("iptables-persistent/autosave_", tasks)

    def test_rules_only_persisted_when_something_actually_changed(
        self,
    ) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        persist_task = tasks.split("Persist iptables rules across reboots", 1)[
            1
        ]
        self.assertIn("netfilter-persistent", persist_task)
        self.assertIn("k3s_ingress_forward_accept_result is changed", persist_task)
        self.assertIn("k3s_ingress_forward_dnat_result is changed", persist_task)

    def test_rules_are_only_persisted_when_a_rule_changed(self) -> None:
        # An unconditional save re-froze the whole live ruleset on every run (removed 2026-10-26).
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")

        self.assertEqual(tasks.count("- netfilter-persistent"), 1)
        self.assertNotIn("Force-persist once", tasks)

    def test_only_libvirts_own_rules_are_dropped_from_the_saved_file(self) -> None:
        tasks = (ROLE_ROOT / "tasks/main.yml").read_text(encoding="utf-8")
        drop_task = tasks.split("Persist iptables rules across reboots", 1)[1]
        pattern = re.search(r"regexp: '(.+)'", drop_task).group(1)

        for line in (
            "-A LIBVIRT_FWI -o virbr11 -j REJECT",
            "[3:180] -A LIBVIRT_PRT -s 192.168.101.0/24 -j MASQUERADE",
        ):
            self.assertRegex(line, pattern)
        for line in (
            ":LIBVIRT_FWI - [0:0]",
            "-A FORWARD -j LIBVIRT_FWI",
            "-A FORWARD -d 192.168.101.10/32 -p tcp -j ACCEPT",
        ):
            self.assertNotRegex(line, pattern)

    def test_runs_against_the_homeserver_not_inside_a_k3s_vm(self) -> None:
        playbook = (
            PROJECT_ROOT / "ansible/playbooks/k3s.yml"
        ).read_text(encoding="utf-8")

        play = playbook.split(
            "Forward ingress traffic to k3s's own Traefik", 1
        )[1]
        self.assertIn("hosts: home_servers", play)

    def test_not_imported_into_site_yml(self) -> None:
        site = (PROJECT_ROOT / "ansible/playbooks/site.yml").read_text(
            encoding="utf-8"
        )

        self.assertNotIn("k3s_ingress_forward", site)


if __name__ == "__main__":
    unittest.main()
