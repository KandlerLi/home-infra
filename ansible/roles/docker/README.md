# docker

Installs Docker Engine from Docker's own apt repository (pinned to Debian
trixie). Always applied (no enable flag) -- every containerized role in
this repo depends on it.

- Adds Docker's apt key and repository, installs the Docker packages, and
  ensures the `docker` service is enabled and running.
- `docker_packages` pins every Docker package to an exact version, and the
  role holds them (`apt-mark hold`), so neither a manual `apt upgrade` nor
  a Recommends pull moves Docker. Renovate reads Docker's apt repository
  (`deb` datasource, rule in `KandlerLi/renovate`'s `config.js`) and opens
  one grouped PR when a new version is out. Merging doesn't roll it out:
  `scripts/roll-out.sh apply` does, and the package upgrade restarts the
  Docker daemon and with it every container on the host. HI-105.
- `docker_daemon_config` (empty by default) lets a caller override
  `/etc/docker/daemon.json` -- e.g. to adjust the default bridge network
  MTU for a guest sitting behind an extra NAT hop, if that's ever needed
  again (was applied for the runner VM once, removed after live testing
  showed the underlying PMTUD path works correctly end-to-end).
  The homeserver sets `dns` there (see `group_vars/all/main.yml`): a
  container fixes its upstream DNS servers when it starts, and the
  containers Docker restores at boot start before dhcpcd has written
  `/etc/resolv.conf` (a link flap right after `ifup` wipes it again), so
  without a fixed server they come up with no DNS at all until
  restarted.

Every other role's containers are created through `community.docker`
modules, not shelled-out `docker` CLI calls.
