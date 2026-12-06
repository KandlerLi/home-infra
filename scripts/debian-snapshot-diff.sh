#!/usr/bin/env bash
# Lists what a Debian snapshot timestamp would upgrade on the homeserver and the k3s VMs, without root. See the debian_snapshot README.

set -Eeuo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
defaults="$(dirname "${script_dir}")/ansible/roles/debian_snapshot/defaults/main.yml"
timestamp="${1:-$(sed -n 's/^debian_snapshot_timestamp: //p' "${defaults}")}"
[[ "${timestamp}" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || { echo "usage: $(basename "$0") [YYYYMMDDTHHMMSSZ]" >&2; exit 1; }

homeserver=julian@192.168.178.100

# A private apt state directory: apt-get update and -s full-upgrade then need no root and leave the system's lists alone.
simulate() {
  cat <<EOF
set -euo pipefail
d=\$(mktemp -d); trap 'rm -rf "\$d"' EXIT
mkdir -p "\$d/lists/partial" "\$d/cache/archives/partial"
{
  echo "deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/${timestamp}/ trixie main non-free-firmware"
  echo "deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/${timestamp}/ trixie-updates main non-free-firmware"
  echo "deb https://deb.debian.org/debian-security trixie-security main non-free-firmware"
  grep -h '^deb ' /etc/apt/sources.list.d/*.list 2>/dev/null || true
  [ ! -e /etc/apt/sources.list.d/docker.sources ] || echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable"
} > "\$d/sources"
printf 'Dir::State::lists "%s/lists/";\nDir::Cache "%s/cache/";\nDir::Etc::sourcelist "%s/sources";\nDir::Etc::sourceparts "/nonexistent";\nDebug::NoLocking "true";\n' "\$d" "\$d" "\$d" > "\$d/apt.conf"
export APT_CONFIG="\$d/apt.conf"
apt-get -qq update
apt-get -s full-upgrade | grep -E '^(Inst|Remv)|^[0-9]+ upgraded' || true
EOF
}

echo "== homeserver (${timestamp})"
simulate | ssh -o BatchMode=yes "${homeserver}" bash -s

for node in 1 2 3; do
  echo "== k3s-node-${node} (${timestamp})"
  simulate | ssh -o BatchMode=yes -o ProxyJump="${homeserver}" \
    -o HostKeyAlias="k3s-node-${node}-via-homeserver" "ansible@192.168.101.1$((node - 1))" bash -s
done
