# nfs_accounts

The host side of every NFS export a k3s workload writes to: one service
account and its directories per entry in `nfs_accounts`
(`defaults/main.yml`). The exports themselves are `nfs_server_exports` in
`group_vars/all/main.yml`; Nextcloud's directories belong to `www-data` and
the `nextcloud_storage` role.

- **Fixed ids:** NFS `root_squash` maps every other writer to `nobody`, which
  can't write into these directories, so each Pod runs as its directory's
  owner and [`k3s-apps`](https://github.com/KandlerLi/k3s-apps) hardcodes the same
  numbers. Changing one here means changing it there too.
- **Runs before `nfs_server`** in `site.yml`: `exportfs -ra` fails while an
  export's directory doesn't exist.
- The PersistentVolumes are in
  [`k3s-bootstrap`](https://github.com/KandlerLi/k3s-bootstrap)' `platform/storage/`.

What writes there, all in `k3s-apps`' `argocd/`. Each keeps 14 days unless
noted:

| Account | Written by | Content |
|---|---|---|
| `authelia-backup` | `authelia/backup-cronjob.yaml` | Online SQLite snapshot of Authelia's database |
| `stalwart-backup` | `stalwart/backup-cronjob.yaml` | Tarball of the mail store; RocksDB only copies consistently while stopped, so the job scales Stalwart to 0 for about a minute |
| `vaultwarden-backup` | `vaultwarden/backup-cronjob.yaml` | Online SQLite snapshot; attachments and Sends are disabled, and a lost `rsa_key.pem` only signs clients out |
| `vikunja-backup` | `vikunja/backup-cronjob.yaml` | Online SQLite snapshot (ADR 0039); attachments are disabled |
| `tickbook-backup` | `tickbook/backup-cronjob.yaml` | Online SQLite snapshot; tickbook's Pod runs as the same ids, since a WAL database is only readable by a process that may write its `-shm` file |
| `minecraft-backup` | the `backup` sidecar in `minecraft/deployment.yaml` | World tarball every 24 hours (ADR 0036); the ids also own the world directory on `k3s-node-3` |
| `paperless` | Paperless itself and `paperless/export-cronjob.yaml` | Live media on the black HDD, the nightly export on the red one (ADR 0023; no 14-day rotation) |
