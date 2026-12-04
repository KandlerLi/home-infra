# vikunja_backup

The destination side of Vikunja's backup (ADR 0039): a service account and
the NFS-exported directory `/mnt/red-hdd/vikunja-backup`, like
`vaultwarden_backup`.

The backup itself runs as a k3s CronJob,
[`k3s-apps`](https://github.com/KandlerLi/k3s-apps)' `argocd/vikunja/backup-cronjob.yaml`. It takes an online
SQLite snapshot of `vikunja.db` (Vikunja keeps running) and gzips it
here; 14 days are kept. Attachments are disabled, so the database is all
there is.

The account's uid/gid (984/979) are set explicitly, because the CronJob
runs as exactly these: NFS `root_squash` maps every other writer to
`nobody`, which can't write into this `0700` directory.

- Repo: [`home-infra`](https://github.com/KandlerLi/home-infra) (this role, `nfs_server_exports`),
  [`k3s-apps`](https://github.com/KandlerLi/k3s-apps) (`argocd/vikunja/backup-cronjob.yaml`),
  [`k3s-bootstrap`](https://github.com/KandlerLi/k3s-bootstrap) (the NFS PersistentVolume)
