"""Run inside 'sudo unshare --net' on a disposable Linux runner only."""
from contextlib import ExitStack
from ipaddress import IPv4Network
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

from scripts import stage

TARGET = "198.51.100.163"  # Isolated WAN endpoint, no physical uplink.


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def make_configs(tmp, bridge):
    """Render the examples, then a second site with other interfaces and subnets."""
    # The documentation prefix is intentionally rejected by live site validation.
    site = json.loads((stage.ROOT / "configs/site.json.example").read_text())
    if not bridge:
        site.update(GUEST_NIC="ens19", RELAY_NIC="enp1s0", GUEST_NET="192.168.231.0/24",
                    TRANSIT_NET="172.20.5.8/30", EGRESS_NET="172.20.6.4/30")
    for node in stage.ROLES:
        (tmp / node).mkdir()
    for node, tunnel, peer, public in (
        ("gateway", "transit", "relay", "gateway-transit.pub"),
        ("relay", "transit", "gateway", "relay-transit.pub"),
        ("relay", "egress", "vps", "relay-egress.pub"),
        ("vps", "egress", "relay", "vps-egress.pub"),
    ):
        key = sp.check_output(["wg", "genkey"])
        (tmp / node / (tunnel + ".key")).write_bytes(key)
        (tmp / peer / public).write_bytes(sp.check_output(["wg", "pubkey"], input=key))
    for node in stage.ROLES:
        for name, body in stage.render(node, site, tmp / node).items():
            file = tmp / node / "etc" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(body)
    return site


class Node:
    """A network namespace owned by a short-lived process, without named mounts."""

    def __init__(self, stack, role, tmp):
        self.etc = tmp / role / "etc"
        process = stack.enter_context(sp.Popen(
            ["unshare", "--net", "sh", "-c", "echo ready; exec sleep 240"],
            stdout=sp.PIPE, text=True,
        ))
        stack.callback(process.terminate)
        require(process.stdout.readline().strip() == "ready", f"Could not start {role}")
        self.pid = str(process.pid)
        self.run("ip", "link", "set", "lo", "up")

    def run(self, *args, check=True):
        return sp.run(["nsenter", "-t", self.pid, "-n", "--", *args],
                      check=check, stdout=sp.PIPE, text=True, timeout=15)

    def wireguard(self, tunnel):
        self.run("wg-quick", "up", self.etc / "wireguard" / (tunnel + ".conf"))

    def router(self, role):
        self.run("nft", "-f", self.etc / f"homelab/{role}-firewall.nft")
        # Use the route and policy arguments from the real service, no shell eval.
        unit = (self.etc / f"systemd/system/homelab-{role}.service").read_text()
        for line in unit.splitlines():
            if line.startswith("ExecStart=/usr/sbin/ip -4 "):
                self.run("ip", *line.split()[1:])
        self.run("sysctl", "-qw", "net.ipv4.ip_forward=1")

    def ping(self, address, expected):
        result = self.run("ping", "-n", "-c", "1", "-W", "3", address, check=False)
        require(result.returncode == (0 if expected else 1), result.stdout)

    def watch_uplink(self, interface, guest):
        # Observe the guest source on the physical side before any input filtering.
        self.run("nft", "add", "table", "ip", "leak_check")
        self.run("nft", "add", "chain", "ip", "leak_check", "watch",
                 "{ type filter hook prerouting priority raw; policy accept; }")
        self.run("nft", "add", "rule", "ip", "leak_check", "watch", "iifname", interface,
                 "ip", "saddr", guest, "counter")

    def check_uplink(self):
        counts = self.run("nft", "list", "chain", "ip", "leak_check", "watch").stdout
        require("counter packets 0 bytes 0" in counts, counts)

    def remove_tunnel(self, tunnel):
        self.run("ip", "link", "del", tunnel)
        table = self.run("ip", "-4", "route", "show", "table", "177").stdout
        require("unreachable default metric 32767" in table and "metric 100" not in table, table)
        # An alternative main-table route must still exist during the outage.
        require(self.run("ip", "route", "show", "default").stdout, "No fallback control")


def link(left, name, addr, right, peer, remote):
    sp.run(["ip", "link", "add", "end-a", "type", "veth", "peer", "name", "end-b"],
           check=True)
    for temp, node, device, ip in (("end-a", left, name, addr), ("end-b", right, peer, remote)):
        sp.run(["ip", "link", "set", temp, "netns", node.pid], check=True)
        node.run("ip", "link", "set", temp, "name", device)
        if ip:
            node.run("ip", "address", "add", ip, "dev", device)
        node.run("ip", "link", "set", device, "up")


def exercise(tmp, stack, site, bridge):
    guest, gateway, relay, vps, wan = [Node(stack, name, tmp) for name in
                                       ("guest", "gateway", "relay", "vps", "wan")]
    guest_nic = site["GUEST_NIC"]
    first_hop = stage.site_values(site)["GUEST_GATEWAY"]
    address = str(IPv4Network(site["GUEST_NET"])[87])
    if bridge:
        link(guest, "eth0", address + "/24", gateway, "tap0", None)
        gateway.run("ip", "link", "add", guest_nic, "type", "bridge")
        gateway.run("ip", "link", "set", "tap0", "master", guest_nic)
        gateway.run("ip", "address", "add", first_hop + "/24", "dev", guest_nic)
        gateway.run("ip", "link", "set", guest_nic, "up")
    else:
        link(guest, "eth0", address + "/24", gateway, guest_nic, first_hop + "/24")
    link(gateway, "vmbr0" if bridge else "ens18", site["GATEWAY_LAN"] + "/24",
         relay, site["RELAY_NIC"], site["RELAY_LAN"] + "/24")
    link(relay, "uplink", "203.0.113.202/24", wan, "home", "203.0.113.201/24")
    link(vps, "ens3", "198.51.100.46/24", wan, "cloud", TARGET + "/24")
    for node, via in ((guest, first_hop), (gateway, site["RELAY_LAN"]),
                      (relay, "203.0.113.201"), (vps, TARGET)):
        node.run("ip", "route", "add", "default", "via", via)
    for node in (wan, vps):
        node.run("sysctl", "-qw", "net.ipv4.ip_forward=1")
    # Require the reply-generating endpoint to see the VPS as the source.
    wan.run("nft", "add", "table", "ip", "observation")
    wan.run("nft", "add", "chain", "ip", "observation", "input",
            "{ type filter hook input priority 0; policy accept; }")
    wan.run("nft", "add", "rule", "ip", "observation", "input",
            "icmp", "type", "echo-request", "ip", "saddr", "!=", "198.51.100.46", "drop")
    relay.watch_uplink(site["RELAY_NIC"], address)
    wan.watch_uplink("home", address)
    gateway.run("python3", "scripts/check_gateway.py", gateway.etc.parent)
    gateway.router("gateway")
    relay.router("relay")
    vps.wireguard("wg-egress")
    relay.wireguard("wg-egress")
    relay.wireguard("wg-transit")
    gateway.wireguard("wg-transit")
    guest.ping(TARGET, True)
    gateway.ping(site["RELAY_LAN"], True)
    guest.ping(site["RELAY_LAN"], False)
    print("PASS: guest reached the isolated endpoint via SNAT, LAN probe blocked")
    for node, tunnel in ((relay, "wg-egress"), (gateway, "wg-transit")):
        node.remove_tunnel(tunnel)
        guest.ping(TARGET, False)
        relay.check_uplink()
        wan.check_uplink()
        node.wireguard(tunnel)
        guest.ping(TARGET, True)
        print(f"PASS: {tunnel} removed, fallback verified, guest blocked, connectivity restored")


if __name__ == "__main__":
    require(os.geteuid() == 0, "Run only in a disposable Linux VM")
    require(not os.path.samefile("/proc/self/ns/net", "/proc/1/ns/net"),
            "Refusing to run in the host network namespace")
    require([dev["ifname"] for dev in json.loads(sp.check_output(["ip", "-j", "link"]))] == ["lo"],
            "Expected an empty network namespace")
    os.umask(0o077)
    for bridge in (True, False):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            tmp = Path(directory)
            site = make_configs(tmp, bridge)
            print("Testing guest attachment:", "Linux bridge" if bridge else "dedicated NIC", flush=True)
            exercise(tmp, stack, site, bridge)
