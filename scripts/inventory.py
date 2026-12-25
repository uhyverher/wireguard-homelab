"""Exact file contract shared by rendering, validation and installation."""
import argparse
import os
from pathlib import Path
import stat

SYSTEM = "systemd/system/"
DROP_IN = SYSTEM + "{}.service.d/10-homelab.conf"

# Role -> template in configs/ROLE -> destinations below /etc.
TEMPLATES = {
    "gateway": {
        "90-homelab.conf.in": ["sysctl.d/90-homelab.conf"],
        "base-dependency.conf.in": [DROP_IN.format("wg-quick@wg-transit")],
        "dhcp.conf.in": ["homelab/dhcp.conf"],
        "gateway-firewall.nft.in": ["homelab/gateway-firewall.nft"],
        "homelab-dhcp.service.in": [SYSTEM + "homelab-dhcp.service"],
        "homelab-gateway.service.in": [SYSTEM + "homelab-gateway.service"],
        "networkd.conf.in": ["systemd/networkd.conf.d/10-homelab.conf"],
        "nftables.conf.in": [DROP_IN.format("nftables")],
        "wg-transit.conf.in": ["wireguard/wg-transit.conf"],
    },
    "relay": {
        "90-homelab.conf.in": ["sysctl.d/90-homelab.conf"],
        "base-dependency.conf.in": [DROP_IN.format("wg-quick@wg-transit"),
                                    DROP_IN.format("wg-quick@wg-egress")],
        "homelab-relay.service.in": [SYSTEM + "homelab-relay.service"],
        "networkd.conf.in": ["systemd/networkd.conf.d/10-homelab.conf"],
        "nftables.conf.in": [DROP_IN.format("nftables")],
        "relay-firewall.nft.in": ["homelab/relay-firewall.nft"],
        "wg-egress.conf.in": ["wireguard/wg-egress.conf"],
        "wg-transit.conf.in": ["wireguard/wg-transit.conf"],
    },
    "vps": {
        "90-homelab-egress.conf.in": ["sysctl.d/90-homelab-egress.conf"],
        "wg-egress.conf.in": ["wireguard/wg-egress.conf"],
    },
}
ROLES = tuple(TEMPLATES)
REQUIRED = {role: {dest for dests in files.values() for dest in dests}
            for role, files in TEMPLATES.items()}


def check_names(role, names):
    expected = REQUIRED[role]
    actual = set(names)
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing or extra:
        raise ValueError(f"{role}: missing={missing!r}, unexpected={extra!r}")


def check_directory(role, root):
    root = Path(root)
    base = root / "etc"
    for directory in (root, base):
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o022):
            raise ValueError(f"Unsafe staging directory: {directory.name!r}")
    files = set()
    pending = list(base.iterdir())
    while pending:
        path = pending.pop()
        rel = path.relative_to(base).as_posix()
        info = path.lstat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError(f"Check owner or write permissions: {rel!r}")
        if stat.S_ISDIR(info.st_mode):
            pending.extend(path.iterdir())
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            raise ValueError(f"Expected a nonempty regular file: {rel!r}")
        if rel.startswith("wireguard/") and stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError(f"Expected mode 0600: {rel!r}")
        files.add(rel)
    check_names(role, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--paths", action="store_true", help="Print verified install paths")
    args = parser.parse_args()
    try:
        check_directory(args.role, args.directory)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Inventory check failed: {exc}\n")
    if args.paths:
        for path in sorted(REQUIRED[args.role]):
            print("etc/" + path)
    else:
        print(f"Inventory OK: {args.role} ({len(REQUIRED[args.role])} files)")
