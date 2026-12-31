# docker_removal

Takes Docker off the homeserver, the last step of
[ADR 0035](https://github.com/KandlerLi/home-infra-docs/blob/main/docs/adr/0035-monitoring-off-the-host.md).
Nothing on the host runs in a container any more.

- Stops before changing anything if Docker still has a container or a volume.
- Purges the packages, their apt source, data and group, and the data and
  accounts of the monitoring containers that moved to k3s or to systemd.
- Removes Docker's firewall rules, also from the saved ones in
  `/etc/iptables`. libvirt's and `k3s_ingress_forward`'s rules stay, and so
  does the `FORWARD` chain's `DROP` policy, which Docker once set and
  [`k3s_ingress_forward`](../k3s_ingress_forward/README.md) sets now.

It does nothing on a second run. Delete the role once it has run on the
homeserver; a freshly installed host never needs it.
