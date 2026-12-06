# reboot_required

Tells Prometheus when a host waits for a reboot, on the homeserver
(`site.yml`) and every k3s VM (`k3s.yml`). HI-102.

- unattended-upgrades and the `debian_snapshot` role install kernel
  updates but never reboot. Debian's `unattended-upgrades` package ships a
  kernel `postinst.d` hook that creates `/run/reboot-required`. Updates to
  libc or other libraries don't create it.
- A systemd timer (every 15 minutes) runs
  `/usr/local/sbin/reboot-required-textfile`, which writes
  `reboot_required.prom` into node_exporter's textfile directory:
  - `node_reboot_required`: 1 while the flag exists, else 0.
  - `node_reboot_required_since_timestamp_seconds`: only while 1. The
    flag's mtime when first seen, kept in `/var/lib/reboot-required/since`,
    since every later kernel install touches the flag again. Cleared once
    the flag is gone, i.e. after the reboot.
- Textfile directory: on the homeserver the monitoring role's
  (`monitoring_backup_textfile_dir`, next to `backups.prom`); on the VMs
  `/var/lib/node-exporter-textfile`. k3s-bootstrap's node-exporter
  DaemonSet reads that as `/host/root/var/lib/node-exporter-textfile`.
- The alerts (`RebootPending` after 7 days, `RebootStatusMissing`) live in
  k3s-apps' `argocd/prometheus/alert_rules.yml`.
