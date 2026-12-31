# storage

Mounts the data drives at `/mnt/black-hdd` and `/mnt/red-hdd`. Always
applied (no enable flag) -- runs early in `site.yml`, before any role that
stores data there.

- Both mounts are `nofail`, so a missing or locked disk can't drop the
  boot into emergency mode before SSH is up. The services in
  `storage_hdd_dependent_services` get a `RequiresMountsFor` drop-in in
  exchange: without either disk they stay down instead of writing into
  the empty mount point on the SSD. Applying this only reloads systemd;
  the dependency takes effect the next time a service starts.

- Mounts the filesystem by UUID (`black_hdd_device_uuid`), not device path
  -- device names like `/dev/sdb` aren't stable across reboots.
- Uses `state: mounted` (not just an fstab entry), so the mount is also
  active immediately, not only after a future reboot.
- Sets ownership to `www-data:www-data` with mode `02770` -- the setgid
  bit means every file *created* under the mount inherits the group, so
  services that share this drive (Nextcloud's data directory, the GitHub runner
  VM's disk) stay consistently group-writable
  without each one managing permissions itself.

## LUKS

A drive whose filesystem sits in a LUKS container gets the container's UUID
in `black_hdd_luks_uuid` / `red_hdd_luks_uuid` (default empty: no container).
The role then adds the crypttab entry and opens the volume through its
systemd unit, where `clevis-luks-askpass` answers the passphrase prompt
through Tang ([`tang_server`](../tang_server/README.md)), at boot as well.

- The filesystem UUID stays the one that gets mounted.
- `nofail` keeps the boot going when Tang can't be reached. The mount waits
  up to 15 minutes for the volume, because after a power cut the Pi running
  Tang may come up later than this host.
- The role never formats a disk or binds it to Tang. Both are manual steps,
  so a wrong variable can't destroy data.
- Emptying the UUID again leaves the crypttab entry in place; remove it by hand.
- When a disk stays locked, or Tang has to be replaced:
  [Encrypted HDDs](https://github.com/KandlerLi/home-infra-docs/blob/main/docs/runbooks/encrypted-hdds.md).

See `tests/test_storage.py` for the invariants this role is expected to
hold (mount-before-use ordering, UUID-based mounting, the setgid bit).
