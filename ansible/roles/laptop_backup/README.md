# laptop_backup

The destination side of the laptop's backup: a service account
`laptop-backup` that can only use SFTP inside the chroot
`/mnt/red-hdd/laptop-restic`, holding the restic repository `repo/`.

The backup itself runs on the laptop: the dotfiles repo's `backup` role
installs restic and an hourly systemd user timer that backs up what neither
Nextcloud nor GitHub holds (password store, GPG, SSH, cloud CLI config).
The repository password is on paper, not on this host.

- sshd: `/etc/ssh/sshd_config.d/laptop-backup.conf` (a `Match User`
  block: chroot, `internal-sftp`, public key only, no forwarding or TTY).
- The key lives in root-owned `/etc/ssh/authorized_keys/laptop-backup`
  with `restrict`; the account has no home directory and no shell.
- A new laptop key: put its public key in `laptop_backup_authorized_key`
  and run the playbook.
- Restore without the laptop key: as the administrator on this host,
  `sudo restic -r /mnt/red-hdd/laptop-restic/repo restore latest --target <dir>`
  with the password from paper (restic comes with `nextcloud_storage`).

- Repo: [`home-infra`](https://github.com/KandlerLi/home-infra) (this role)
