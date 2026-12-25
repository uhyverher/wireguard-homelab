"""Refuse to install DHCP on an uplink or a misaddressed guest interface."""
import json
from pathlib import Path
import subprocess
import sys


def staged_dhcp(text):
    """Return the interface and gateway address from the staged DHCP file."""
    settings = [line.split("=", 1) for line in text.splitlines() if "=" in line and line[0] != "#"]
    nics = [value for key, value in settings if key == "interface"]
    gateways = [value[2:] for key, value in settings if key == "dhcp-option" and value.startswith("3,")]
    if len(nics) != 1 or len(gateways) != 1:
        raise ValueError("Expected one guest interface and one gateway in the staged DHCP file.")
    return nics[0], gateways[0]


def check(nic, address, links, defaults):
    if any(route.get("dev") == nic or
           any(hop.get("dev") == nic for hop in route.get("nexthops", []))
           for route in defaults):
        raise ValueError(f"{nic} has a default route. Select the isolated guest interface.")
    matches = [link for link in links if link["ifname"] == nic]
    if len(matches) != 1 or "UP" not in matches[0]["flags"]:
        raise ValueError(f"Configure and bring up {nic} before installing the gateway.")
    addresses = [(a["local"], a["prefixlen"]) for a in matches[0]["addr_info"]
                 if a["family"] == "inet"]
    if addresses != [(address, 24)]:
        raise ValueError(f"Expected only {address}/24 on {nic}. Check the guest network.")


def ip(*args):
    return json.loads(subprocess.check_output(["ip", "-j", *args], text=True))


def main():
    conf = Path(sys.argv[1]) / "etc/homelab/dhcp.conf"
    nic, address = staged_dhcp(conf.read_text())
    routes = ip("-4", "route", "show", "table", "all", "default")
    routes += ip("-6", "route", "show", "table", "all", "default")
    check(nic, address, ip("address", "show"), routes)
    print(f"Gateway address OK on {nic}. Confirm isolation in the hypervisor separately.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Gateway preflight failed: {exc}")
