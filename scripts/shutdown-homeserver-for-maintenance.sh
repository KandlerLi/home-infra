#!/usr/bin/env bash

set -Eeuo pipefail

readonly DATA_MOUNT="/mnt/black-hdd"
readonly VM_STOP_TIMEOUT_SECONDS=300

services_may_be_stopped=false

usage() {
  cat <<'EOF'
Usage: sudo bash shutdown-homeserver-for-maintenance.sh [--check]

Safely prepare the homeserver for hardware maintenance by shutting down
the running libvirt VMs and then powering off the host.

Options:
  --check  Run read-only preflight checks without stopping or powering off.
  -h, --help
           Show this help text.
EOF
}

die() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

on_exit() {
  local status=$?

  if ((status != 0)) && [[ "$services_may_be_stopped" == true ]]; then
    printf '%s\n' \
      'Poweroff was not completed. Some VMs may be stopped.' \
      'Resolve the reported error, then either rerun this script or start them' \
      'again (sudo virsh start <vm>).' >&2
  fi
}

trap on_exit EXIT

read_running_vms() {
  local virsh_output
  local vm_name
  running_vms=()

  command -v virsh >/dev/null || return 0
  virsh_output=$(virsh list --name) || die "Could not read libvirt VM state."
  while IFS= read -r vm_name; do
    [[ -n "$vm_name" ]] && running_vms+=("$vm_name")
  done <<<"$virsh_output"
}

# Reverse name order, so k3s-node-2 (runners) goes down before k3s-node-1 (server).
shutdown_running_vms() {
  local vm_name
  local deadline
  local -a vms_in_order=()

  read_running_vms
  ((${#running_vms[@]} > 0)) || return 0
  mapfile -t vms_in_order < <(printf '%s\n' "${running_vms[@]}" | sort -r)

  for vm_name in "${vms_in_order[@]}"; do
    printf 'Shutting down VM %s...\n' "$vm_name"
    virsh shutdown "$vm_name" >/dev/null || die "Could not request shutdown of VM $vm_name."
    deadline=$((SECONDS + VM_STOP_TIMEOUT_SECONDS))
    while [[ "$(virsh domstate "$vm_name" 2>/dev/null)" != "shut off" ]]; do
      ((SECONDS < deadline)) \
        || die "VM $vm_name still running after $VM_STOP_TIMEOUT_SECONDS seconds; refusing to power off."
      sleep 5
    done
  done
}

check_prerequisites() {
  local command_name
  local failed_units

  ((EUID == 0)) || die "Run this script with sudo."

  for command_name in mountpoint systemctl; do
    command -v "$command_name" >/dev/null \
      || die "Required command is unavailable: $command_name"
  done

  mountpoint --quiet "$DATA_MOUNT" \
    || die "$DATA_MOUNT is not mounted; inspect storage before continuing."

  read_running_vms

  failed_units=$(systemctl --failed --no-legend --plain || true)
  if [[ -n "$failed_units" ]]; then
    printf 'WARNING: failed systemd units were found:\n%s\n' "$failed_units" >&2
  fi
}

mode="shutdown"

case "${1:-}" in
  "") ;;
  --check) mode="check" ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

check_prerequisites

printf 'Preflight passed:\n'
printf '  %s is mounted.\n' "$DATA_MOUNT"
if ((${#running_vms[@]} > 0)); then
  printf '  Running VMs, to be shut down first: %s\n' "${running_vms[*]}"
else
  printf '  No running virtual machines were found.\n'
fi

if [[ "$mode" == "check" ]]; then
  printf 'Check completed; no services were stopped.\n'
  exit 0
fi

printf '\nThis will shut down the VMs, Nextcloud with them, and power off the homeserver.\n'
printf 'Confirm that users have finished uploads and a suitable backup exists.\n'
printf 'Type POWER OFF to continue: '
read -r confirmation </dev/tty

[[ "$confirmation" == "POWER OFF" ]] || die "Confirmation did not match; no changes made."

services_may_be_stopped=true
shutdown_running_vms

printf 'After the next boot the VMs start by themselves (autostart).\n'
printf '%s\n' \
  'Wake-on-LAN may power the host back on within a minute: disconnect power' \
  'as soon as it is off, before touching any hardware.'
printf 'Flushing filesystem buffers and powering off now...\n'
sync
systemctl poweroff
