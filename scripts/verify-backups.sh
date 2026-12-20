#!/usr/bin/env bash
# Restore drill for the homeserver's backups, run from the laptop: see home-infra-docs' runbooks/verify-backups.md.

set -Eeuo pipefail

host="julian@192.168.178.100"

fail() {
  echo "verify-backups: $1" >&2
  exit 1
}

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
remote_script="${script_dir}/verify-backups-remote.sh"
[ -f "${remote_script}" ] || fail "${remote_script} not found"

read -rsp "sudo password homeserver: " sudo_pw
echo

# The password travels on stdin only.
remote_b64="$(base64 -w0 "${remote_script}")"
printf '%s\n' "${sudo_pw}" \
  | ssh "${host}" "sudo -S -p '' bash -c \"\$(echo ${remote_b64} | base64 -d)\""
