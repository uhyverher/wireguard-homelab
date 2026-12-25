#!/usr/bin/env python3
"""Build a private, reviewable /etc tree for one node. No live changes."""
import argparse
import base64
from ipaddress import IPv4Address, IPv4Network
import itertools
import json
import os
from pathlib import Path
import re

if __package__:
    from .inventory import ROLES, TEMPLATES, check_names
else:
    from inventory import ROLES, TEMPLATES, check_names

ROOT = Path(__file__).resolve().parents[1]
KEYS = {
    "TRANSIT_PRIVATE": "transit.key",
    "EGRESS_PRIVATE": "egress.key",
    "GATEWAY_TRANSIT_PUBLIC": "gateway-transit.pub",
    "RELAY_TRANSIT_PUBLIC": "relay-transit.pub",
    "RELAY_EGRESS_PUBLIC": "relay-egress.pub",
    "VPS_EGRESS_PUBLIC": "vps-egress.pub",
}
TOKEN = re.compile(r"@([A-Z_]+)@")

NICS = ("GUEST_NIC", "RELAY_NIC", "WAN")
SUBNETS = {"GUEST_NET": 24, "TRANSIT_NET": 30, "EGRESS_NET": 30}
FIELDS = {"GATEWAY_LAN", "RELAY_LAN", "VPS_IP", *NICS, *SUBNETS}
PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def is_private(network):
    return any(network.subnet_of(block) for block in PRIVATE)


def validate_site(site):
    if not isinstance(site, dict) or set(site) != FIELDS:
        raise ValueError("Use the complete set of fields in configs/site.json.example")
    if any(type(value) is not str for value in site.values()):
        raise ValueError("All site values must be strings")
    for field in NICS:
        if (not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,14}", site[field])
                or site[field] in {"lo", "wg-transit", "wg-egress", "tailscale0"}):
            raise ValueError(f"Invalid or reserved interface name in {field}")
    public = IPv4Address(site["VPS_IP"])
    if not public.is_global or public.is_multicast or public.is_reserved:
        raise ValueError("Set VPS_IP to your assigned public IPv4 address")
    networks = {}
    for field, prefix in SUBNETS.items():
        try:
            network = IPv4Network(site[field])
        except ValueError as error:
            raise ValueError(f"Invalid {field}: {error}") from None
        if network.prefixlen != prefix or not is_private(network):
            raise ValueError(f"{field} must be a private /{prefix}")
        networks[field] = network
    gateway, relay = IPv4Address(site["GATEWAY_LAN"]), IPv4Address(site["RELAY_LAN"])
    lan = IPv4Network(f"{gateway}/24", strict=False)
    edges = (lan.network_address, lan.broadcast_address)
    if (gateway == relay or relay not in lan or not is_private(lan)
            or gateway in edges or relay in edges):
        raise ValueError("GATEWAY_LAN and RELAY_LAN must be two distinct hosts on one private /24")
    networks["the LAN of GATEWAY_LAN"] = lan
    for (one, a), (two, b) in itertools.combinations(networks.items(), 2):
        if a.overlaps(b):
            raise ValueError(f"{one} ({a}) overlaps {two} ({b})")


def site_values(site):
    """Add the addresses derived from the three project subnets."""
    guest = IPv4Network(site["GUEST_NET"])
    transit = list(IPv4Network(site["TRANSIT_NET"]).hosts())
    egress = list(IPv4Network(site["EGRESS_NET"]).hosts())
    return {
        **site,
        "GUEST_GATEWAY": str(guest[1]),
        "GUEST_FIRST": str(guest[2]),
        "GUEST_LAST": str(guest[254]),
        "DHCP_FIRST": str(guest[40]),
        "DHCP_LAST": str(guest[180]),
        "TRANSIT_GATEWAY": str(transit[0]),
        "TRANSIT_RELAY": str(transit[1]),
        "EGRESS_VPS": str(egress[0]),
        "EGRESS_RELAY": str(egress[1]),
    }


def read_key(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular key file: {path.name}")
    if path.suffix == ".key" and (path.stat().st_mode & 0o077 or path.stat().st_uid != os.geteuid()):
        raise ValueError(f"Check owner and mode 0600 for {path.name}")
    value = path.read_text().strip()
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError:
        raw = b""
    if len(raw) != 32 or not any(raw) or base64.b64encode(raw).decode() != value:
        raise ValueError(f"Invalid WireGuard key in {path.name}")
    return value


def render(role, site, key_dir):
    values = site_values(site)
    result = {}
    for name, destinations in TEMPLATES[role].items():
        template = (ROOT / "configs" / role / name).read_text()
        for field in TOKEN.findall(template):
            if field not in values:
                values[field] = read_key(key_dir / KEYS[field])
        content = TOKEN.sub(lambda match: values[match[1]], template)
        result.update(dict.fromkeys(destinations, content))
    check_names(role, result)
    return result


def stage(role, site, key_dir, out):
    validate_site(site)
    out = out.resolve()
    if out == ROOT or ROOT in out.parents or out == Path("/etc") or Path("/etc") in out.parents:
        raise ValueError("Choose a new private staging directory outside the repository and /etc")
    rendered = render(role, site, key_dir)
    out.mkdir(mode=0o700, exist_ok=False)
    for rel, data in rendered.items():
        dest = out / "etc" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("x") as stream:
            os.fchmod(stream.fileno(), 0o600 if rel.startswith("wireguard/") else 0o644)
            stream.write(data)
    return sorted(rendered)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--site", type=Path, required=True, help="your private site.json")
    parser.add_argument("--keys", type=Path, required=True, help="directory with the WireGuard keys")
    parser.add_argument("--out", type=Path, required=True, help="new directory to create")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        for path in stage(args.role, json.loads(args.site.read_text()), args.keys, args.out):
            print("Staged", path)
    except json.JSONDecodeError as error:
        parser.exit(1, f"Could not stage: {args.site} is not valid JSON: {error}\n")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Could not stage: {error}\n")


if __name__ == "__main__":
    main()
