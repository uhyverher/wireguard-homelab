#!/bin/bash
# Run as root on the destination. Checks files without starting services.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: bash scripts/validate.sh STAGING_DIRECTORY gateway|relay|vps" >&2; exit 1; }
stage=$1
role=$2
python3 "$(dirname -- "$0")/inventory.py" "$role" "$stage"
base=$stage/etc
shopt -s nullglob
for f in "$base"/wireguard/wg-*.conf; do
    wg-quick strip "$f" >/dev/null
done
for f in "$base"/homelab/*.nft; do
    nft --check --file "$f"
done
if [[ -f "$base/homelab/dhcp.conf" ]]; then
    dnsmasq --test --conf-file="$base/homelab/dhcp.conf"
fi
units=("$base"/systemd/system/*.service)
if (( ${#units[@]} )); then
    systemd-analyze verify "${units[@]}"
fi
echo 'File checks complete. Peer identity, existing rules and live connectivity still require verification.'
