# tickbook_backup

The destination side of tickbook's backup: a service account and the
NFS-exported directory `/mnt/red-hdd/tickbook-backup`, like
`vikunja_backup`.

The backup itself runs as a k3s CronJob,
[`k3s-apps`](https://github.com/KandlerLi/k3s-apps)' `argocd/tickbook/backup-cronjob.yaml`. It takes an online
SQLite snapshot of `tickbook.db` (tickbook keeps running) and gzips it
here; 14 days are kept. The database is all the app stores.

The account's uid/gid (973/973) are set explicitly, because the CronJob
runs as exactly these: NFS `root_squash` maps every other writer to
`nobody`, which can't write into this `0700` directory. tickbook's Pod
runs as the same ids, since a SQLite database in WAL mode can only be
read by a process that may write its `-shm` file.

- Repo: [`home-infra`](https://github.com/KandlerLi/home-infra) (this role, `nfs_server_exports`),
  [`k3s-apps`](https://github.com/KandlerLi/k3s-apps) (`argocd/tickbook/`),
  [`k3s-bootstrap`](https://github.com/KandlerLi/k3s-bootstrap) (the NFS PersistentVolume)
