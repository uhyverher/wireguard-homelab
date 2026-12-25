#!/bin/bash
# New installations only. Validate first, refuse collisions, never start services.
set -euo pipefail
fail() { printf 'Not installed: %s\n' "$*" >&2; exit 1; }
[[ $# == 2 ]] || fail "Usage: bash scripts/install-new.sh /root/STAGING_DIRECTORY gateway|relay|vps"
[[ $EUID -eq 0 ]] || fail "Run as root"
stage=$1
role=$2
[[ $stage == /root/* ]] || fail "Use the full path of a staging directory below /root, got $stage"
[[ ! -L "$stage" && -d "$stage/etc" ]] || fail "No staged etc directory in $stage. Run scripts/stage.py first"
[[ $(stat -c '%u:%a' "$stage") == 0:700 ]] || fail "$stage must be owned by root with mode 0700"
scripts=$(dirname -- "$0")
bash "$scripts/validate.sh" "$stage" "$role"
if [[ $role == gateway ]]; then
    python3 "$scripts/check_gateway.py" "$stage"
fi
paths=$(python3 "$scripts/inventory.py" "$role" "$stage" --paths)
mapfile -t files <<< "$paths"
cd "$stage"
(( ${#files[@]} > 0 ))
for f in "${files[@]}"; do
    [[ ! -e "/$f" && ! -L "/$f" ]] || fail "/$f already exists. This installer never overwrites files"
done
if [[ ! -d /etc/wireguard ]]; then install -d -m 0700 /etc/wireguard; fi
for f in "${files[@]}"; do
    mode=0644
    if [[ $f == etc/wireguard/* ]]; then mode=0600; fi
    install -D -m "$mode" "$f" "/$f"
    echo "Installed /$f"
done
