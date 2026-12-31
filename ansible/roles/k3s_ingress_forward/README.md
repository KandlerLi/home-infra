# k3s_ingress_forward

Opt-in (`k3s_ingress_forward_enabled`, default `false`, set `true` in
`ansible/inventory/group_vars/all/main.yml` -- see that variable's own
comment there for why it's persisted, not passed via `-e`) iptables
DNAT relay on the homeserver, forwarding its own public/LAN-facing ports
straight through to a k3s Service at `192.168.101.10`, unmodified at
the packet level -- k3s's own Traefik ([`k3s-apps`](https://github.com/KandlerLi/k3s-apps)' own
`modules/ingress/`) originally, now also Blocky's own DNS Service
([`k3s-apps`](https://github.com/KandlerLi/k3s-apps)' own `modules/blocky/`).

- **A relay, not a proxy.** The k3s VM's own network
  (`192.168.101.0/24`) is deliberately unreachable from the LAN --
  isolated libvirt NAT, `k3s_node`'s own README explains why. Rather
  than bridging it onto the LAN, this role makes the homeserver a
  thin, invisible packet forward: the FRITZ!Box's own port-forward
  (manual, out-of-band, not in any repo) keeps targeting the
  homeserver's LAN IP exactly as it does today; this role is the only
  thing that changes what happens after that.
- **DNAT, not a TLS-terminating proxy** -- deliberately, because
  ACME's TLS-ALPN-01 challenge (`tlsChallenge` in k3s's own Traefik
  config) needs the real public TLS handshake to reach whatever's
  actually issuing the certificate. A relay below the TLS layer keeps
  that end-to-end; anything that terminated TLS itself here would
  break it.
- **A separate concern from `shared_ingress`.** This role manages
  packet forwarding, not reverse-proxy config, and outlives
  `shared_ingress` regardless of that migration's own outcome --
  deliberately not folded into it.
- **The `FORWARD`-chain rule is the real substance here, not the
  DNAT rule.** libvirt's own `LIBVIRT_FWI` chain only accepts
  `RELATED,ESTABLISHED` traffic into a NAT-mode network by default,
  rejecting a fresh externally-initiated connection otherwise -- see
  [`home-infra-docs`](https://github.com/KandlerLi/home-infra-docs)' history.md ("k3s learning
  cluster") for the full reasoning. This role inserts its own
  narrowly-scoped `ACCEPT` at the very top of the base `FORWARD`
  chain, ahead of libvirt's own chains.
- **The `FORWARD` policy is `DROP`**: this host forwards only what a rule
  here or in libvirt's chains accepts. Docker used to set that policy; since
  it is gone (ADR 0035), this role does.
- **`k3s_ingress_forward_rules` is a list**, not a fixed pair of
  ports, specifically so a rehearsal can override it at apply time
  (e.g. `-e '{"k3s_ingress_forward_rules": [{"public_port": 8443,
  "target_port": 443}]}'`) without touching this role's own defaults
  -- forwarding a throwaway external port straight to Traefik's real
  `websecure` entryPoint (443) internally, so Traefik's own config
  needs no separate test entryPoint of its own.
- **Port 25 (inbound SMTP)** is forwarded tcp-only to [`k3s-apps`](https://github.com/KandlerLi/k3s-apps)'
  `stalwart-smtp` Service (`argocd/stalwart`). The FRITZ!Box's own port-forward for 25 is
  manual and out-of-band, IPv4 only, targeting the homeserver's LAN IP
  -- redo it from a runbook if the router is ever reset. Only 25 is
  exposed publicly; submission and IMAP are not.
- **Each rule may set its own `target_ip`**, defaulting to node-1
  (`k3s_ingress_forward_target_ip`). Only the addresses in
  `k3s_ingress_forward_allowed_target_ips` pass the assert: node-1, and
  node-3 for Minecraft (ADR 0036), whose rules DNAT to that node's fixed
  NodePorts, since k3s' servicelb doesn't run on the tainted node.
- **Removing a rule from the list doesn't delete it live**: the role only
  touches listed rules, and a stale DNAT earlier in `PREROUTING` would keep
  matching first. Delete it in the same change, with a one-time task in its
  exact old shape.
- **Each rule has its own `protocol`**, defaulting to `tcp` (every
  rule needed only tcp until DNS) -- DNS needs both `tcp` and `udp`
  forwarded to the same port, so Blocky's own entry is two rules, not
  one.
- **The DNAT rule excludes traffic arriving via the k3s VM's own
  bridge** (`in_interface: "!virbr11"`) **and is restricted to this
  host's own address** (`destination: "{{ ansible_host }}"`). Both
  guard against the same class of hairpin bug -- the VM's own outbound
  traffic, and this host's own locally-originated traffic,
  respectively, both re-entering `PREROUTING` and matching the rule's
  `destination_port` just like real inbound traffic. See
  history.md for the two real incidents (an `ImagePullBackOff`
  and a Nextcloud AIO/`ghcr.io` crash loop) that found each gap.
- **One rule matches another address, `203.0.113.10:443`** (ADR 0043). The
  robot vacuum refuses private addresses for its cloud, so Blocky gives it
  this one, which RFC 5737 reserves for documentation. A static route in the
  FRITZ!Box (by hand) sends it to the homeserver, and this rule on to
  Traefik. It opens nothing to the internet, where the address isn't routed.
  Anything else sent to it is dropped by the `FORWARD` policy.
- **Answers from that address go back through the FRITZ!Box**
  (`robot-return-path.service`). LAN clients reach `203.0.113.10` through the
  FRITZ!Box, but the homeserver would answer them directly. The FRITZ!Box then
  sees half a connection and can drop the rest: from a laptop on the WLAN nearly
  every connection hung. The unit marks only answers of connections that were
  opened to this address, and a routing table of its own sends them to the
  FRITZ!Box. If the unit fails, answers take the direct way as before.
  `k3s_ingress_forward_robot_return_path: false` removes it again. Changing the
  mark, table or gateway needs an apply with `false` first.
- **Persisted via `iptables-persistent`** (`netfilter-persistent
  save`, only when a rule actually changed) so the relay survives a
  reboot -- debconf-preseeded to skip its install-time interactive
  prompt.
- **libvirt's own rules are not saved.** libvirt adds them at every
  start, so a saved copy came back as a duplicate after each reboot. Its
  empty chains and their jumps stay in the file: they keep this role's
  `ACCEPT` rules ahead of libvirt's.
- **A real toggle, not just a skip-guard**: `state` on both iptables
  tasks flips between `present`/`absent` off
  `k3s_ingress_forward_enabled` directly, so disabling this role
  actually removes the rules again rather than merely skipping their
  creation on a fresh host. See history.md for the outage a
  forgotten `-e` flag caused before this variable was persisted in
  inventory.
