#!/usr/bin/env bash
# One command of the server's deploy script (docs/deploy.md §10) over SSH, for the Deploy workflow. The key is on disk
# only while the command runs. usage: VPS_HOST, VPS_USER, VPS_SSH_PRIVATE_KEY and VPS_KNOWN_HOSTS set, vps.sh status|apply
set -euo pipefail
umask 077
[[ $VPS_HOST =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ && $VPS_USER =~ ^[a-z_][a-z0-9_-]*$ ]] || { echo 'Check VPS_HOST and VPS_USER.' >&2; exit 1; }
[[ $# == 1 && $1 =~ ^(status|apply)$ ]] || { echo 'Expected status or apply.' >&2; exit 1; }
ssh_dir=$(mktemp -d)
trap 'rm -rf -- "$ssh_dir"' EXIT
printf '%s\n' "$VPS_SSH_PRIVATE_KEY" > "$ssh_dir/key"
printf '%s\n' "$VPS_KNOWN_HOSTS" > "$ssh_dir/known_hosts"
ssh -T -F /dev/null -i "$ssh_dir/key" -o BatchMode=yes -o IdentitiesOnly=yes \
  -o "UserKnownHostsFile=$ssh_dir/known_hosts" -o GlobalKnownHostsFile=/dev/null \
  -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 "$VPS_USER@$VPS_HOST" "$1"
