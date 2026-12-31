# unattended_upgrades

Daily unattended **security** updates (Debian's `trixie-security` only)
on the homeserver (`site.yml`) and both k3s VMs (`k3s.yml`). Tracker #42.

- Point releases come through the `debian_snapshot` role's pinned
  timestamp, Alloy through the `monitoring` role's pinned version, both
  bumped by Renovate; speedtest stays manual.
  `52unattended-upgrades-local` `#clear`s the origin list from Debian's
  own `50unattended-upgrades`, which also takes point releases.
- **No automatic reboots**, and no automatic service restarts beyond
  what a package's own maintainer scripts do: the role removes
  needrestart (HI-108). An automatic restart of `nfs-server` or
  `libvirtd` would interrupt k3s. Reboots stay deliberate: the
  `RebootPending` alert (`reboot_required` role) says when one is due.
- Runs via Debian's `apt-daily.timer`/`apt-daily-upgrade.timer` (around
  06:00 with a random delay). Log: `/var/log/unattended-upgrades/`.

Check what a run would install:
```bash
sudo unattended-upgrade --dry-run --debug 2>&1 | grep -E "Allowed origins|Packages that will be upgraded"
```
