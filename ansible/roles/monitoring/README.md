# monitoring

The host-side half of the monitoring (`monitoring_enabled`, default
`false`; ADR 0017, 0019, 0035). Prometheus, Loki, blackbox_exporter,
Grafana and Alertmanager all run in k3s (`monitoring` namespace,
[`k3s-apps`](https://github.com/KandlerLi/k3s-apps)' `argocd/`). What stays here is what has to sit on this
physical host:

- **node_exporter** (host metrics, plus the backup-freshness textfile
  below): Debian's `prometheus-node-exporter` with a systemd drop-in, on
  loopback and on `192.168.101.1`
  (`monitoring_node_exporter_k3s_bind_address`) for k3s' Prometheus. That
  address only exists once libvirt's network is up, so after a boot the
  unit restarts every 5 s until it does.
- **Alloy** (`monitoring_alloy_enabled`): ships this host's systemd
  journal to k3s' Loki (`monitoring_alloy_loki_address`, validated to be
  `loki-svc` at `192.168.101.10:3100`), labels `unit`, `level`,
  `syslog_identifier`, `boot_id` (`boot_id` picks out the boot before a
  crash). Grafana's `alloy` package, pinned to an exact version
  (`monitoring_alloy_version`) and held; Renovate bumps it. It runs as
  the package's `alloy` account, never as root, and of `/var/log` only
  sees the journal, read-only; its UI stays on loopback.
- **smartd** (`smartmontools`, Debian's default configuration): checks
  every disk's SMART status every 30 minutes and logs to the journal.
  Problems (failed health check, pending or uncorrectable sectors, new
  errors) are logged as critical, which k3s-apps'
  `argocd/loki/smartd.yml` turns into the `DiskSmartProblem` alert.
- **Backup freshness**: host-side backups (`monitoring_backup_markers`)
  are the mtime of a file each run only writes on success, exported by
  the `backup-freshness` timer through node_exporter's textfile
  collector as `backup:last_success_timestamp_seconds{backup=...}`.
  The rules (`BackupStale`, `BackupMissing`), and the list of k3s
  CronJob backups, are in k3s-apps' `argocd/prometheus/alert_rules.yml`:
  a new backup needs adding there.

`monitoring_node_exporter_k3s_bind_address` is additive (loopback keeps
working) and locked to `192.168.101.1` by validation, never `0.0.0.0`.

Alerting is k3s' business: Alertmanager notifies ntfy and email itself
(`k3s-apps`' `argocd/alertmanager/`).
