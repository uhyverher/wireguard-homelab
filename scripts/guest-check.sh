#!/bin/bash
# IPv4 identity and IPv6 baseline for one guest. No changes to the network.
set -euo pipefail

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
unknown() { printf 'INCONCLUSIVE: %s\n' "$*" >&2; exit 2; }
[[ $# == 1 && -n $1 ]] || unknown "Usage: bash scripts/guest-check.sh EXPECTED_VPS_IPV4"
valid_ipv4() {
    local octet
    [[ $1 =~ ^([0-9]{1,3})[.]([0-9]{1,3})[.]([0-9]{1,3})[.]([0-9]{1,3})$ ]] || return 1
    for octet in "${BASH_REMATCH[@]:1}"; do
        (( 10#$octet <= 255 )) || return 1
    done
}
expected=$1
valid_ipv4 "$expected" || unknown "Expected a numeric VPS IPv4 address"
for tool in ip curl getent; do
    command -v "$tool" >/dev/null || unknown "Missing command: $tool"
done

# Capture status separately. An unsuccessful route query is not an empty table.
routes=$(ip -6 route show default) || unknown "Could not read the IPv6 routing table"
[[ -z $routes ]] || fail "An IPv6 default route is present"

# Ignore local curl profiles and proxies. A numeric address removes DNS from
# the IPv6 probe. Only connect failure (7) plus no default meets this baseline.
opts=(-q --silent --noproxy '*')
actual=$(curl "${opts[@]}" -4 --fail --max-time 10 https://api.ipify.org) ||
    unknown "IPv4 identity service unavailable (curl $?)"
valid_ipv4 "$actual" || unknown "Invalid IPv4 service response"
[[ $actual == "$expected" ]] || fail "Unexpected IPv4 egress"

if curl "${opts[@]}" -6 --max-time 5 --output /dev/null 'https://[2606:4700:4700::1111]/'; then
    fail "IPv6 HTTPS is reachable"
else
    status=$?
    [[ $status == 7 ]] || unknown "IPv6 probe returned curl $status"
fi

for name in example.org example.net; do
    getent ahostsv4 "$name" >/dev/null || unknown "Could not resolve $name"
done
echo 'PASS: expected IPv4, no IPv6 default, IPv6 connect failed, both names resolved.'
echo 'Use field check 02 to verify the DNS path.'
