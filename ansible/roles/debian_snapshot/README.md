# debian_snapshot

Pins every Debian package on the homeserver (`site.yml`) and the k3s VMs
(`k3s.yml`) to one point in time: `trixie` and `trixie-updates` come from
`snapshot.debian.org/archive/debian/<debian_snapshot_timestamp>/`, so
the installed versions are whatever Debian shipped at that timestamp,
and Git says which one that is. HI-106.

- `trixie-security` stays on the live archive. unattended-upgrades keeps
  installing security fixes daily (`unattended_upgrades` role), without
  waiting for a timestamp bump.
- The role writes `/etc/apt/sources.list.d/debian.sources` and removes
  `/etc/apt/sources.list` (the installer's, which points at the live
  archive). Third-party sources (Docker, speedtest) are not touched.
- Every run does `apt full-upgrade` to the snapshot's versions, so a
  rollout after a timestamp bump installs the new point release.
  needrestart only lists pending service restarts (`NEEDRESTART_MODE=l`),
  and nothing reboots: kernel and libc updates take effect at the next
  deliberate reboot. Package maintainer scripts still restart their own
  services (e.g. `sshd`, `libvirtd`), as a manual `apt upgrade` would.
- Held packages (the Docker packages, `docker` role) stay where they are.
- `Check-Valid-Until: no`: `trixie-updates`' Release file expires after a
  week, and a snapshot is by definition older than that.

## Updating

Renovate (`KandlerLi/renovate`, custom datasource on
`snapshot.debian.org/mr/timestamp/`) proposes the newest timestamp that
is at least three days old, once a month, as its own PR. After merging,
roll out both playbooks:

```bash
scripts/roll-out.sh apply
scripts/roll-out-k3s.sh apply
```

To see what a timestamp would install before merging, run
`scripts/debian-snapshot-diff.sh <timestamp>` (no argument: the pinned
one). It simulates `apt full-upgrade` against that snapshot on the
homeserver and every VM, in a private apt state directory, without root.
`scripts/roll-out.sh dry-run` can't show it: in check mode the sources
aren't rewritten, so apt still simulates against the old snapshot.

The Raspberry Pi (`rasp.yml`) is not covered.
