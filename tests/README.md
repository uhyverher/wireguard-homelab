# What the tests prove

[Project overview](../README.md) · [Original hardware results](network-audit.md)

## Local regression checks

Run from the checkout root with Bash, Python 3.10+ and Git. No device credentials or network access are required.

```bash
python3 -m unittest discover -s tests -v
```

The [renderer tests](test_stage.py) verify key placement, role-specific files, validation and routing order. The [regression suite](test_checks.py) removes each required file individually. It also checks that the guest script never reports PASS after a failed route lookup or DNS error. The expected result is exit 2, INCONCLUSIVE.

## Disposable Linux lab

Run only on a fresh Linux VM with root privileges, network namespace support and kernel WireGuard. The [CI definition](../.github/workflows/check.yml) lists dependencies. No live keys or site configuration are used.

```bash
sudo unshare --net bash tests/check-native.sh
sudo unshare --net python3 -m tests.network_smoke
```

The native checks parse temporary configurations. The integration test creates a separate network stack for each of five roles, using virtual Ethernet pairs, a bridge, two WireGuard interfaces on the relay and ephemeral key pairs. The entire scenario runs twice. The first run uses a Linux bridge and the example subnets. The second uses a dedicated guest interface, other interface names and other subnets. The installer preflight runs inside the simulated gateway. The WAN has no physical uplink. The test deliberately uses the example address reserved for documentation. The normal deployment generator rejects this address.

| Step | Required observation |
|---|---|
| Connected | A guest ping succeeds at the simulated WAN, which drops echo requests from any source other than the VPS address |
| LAN control | The gateway can ping the relay LAN address while the guest cannot |
| Remove relay egress | The guest loses connectivity, the main default still exists and table 177 keeps the unreachable fallback |
| Restore egress | A fresh guest ping succeeds |
| Remove and restore transit | Same outage and recovery, this time on the gateway |
| Uplink counters | No packet with the guest's original source reaches either monitored uplink during the checks |

A nonzero exit fails CI. Each namespace disappears when its owning process exits. No physical NIC or existing WireGuard interface is moved.

The simulation uses the repository firewall templates, routing arguments from the systemd units and WireGuard hooks. It uses a static guest address and manually starts the components. It does not exercise DHCP lease negotiation, systemd startup ordering, Proxmox-specific firewall chains, UFW, the cloud provider, Tailscale or real Wi-Fi.

## Install lab

This lab is separate from CI and is not included in the repository. It followed [install.md](../docs/install.md) step by step on four Ubuntu 24.04 containers with their own systemd, as gateway, relay, VPS and guest, plus a simulated home router and internet. The containers used userspace WireGuard, because the test machine had no kernel module. CI covers kernel WireGuard. The last run was on 2026-12-25 with the files in the first public release.

| Step | Observed |
|---|---|
| Install from the guide, gateway configured with Netplan, relay using nftables 1.0.2 | All services started. The guest got a DHCP lease and left through the VPS address |
| Stop each tunnel in turn, then the whole VPS | Guest offline, no guest packet on the LAN or the home uplink |
| Start, restart, reload and stop `nftables.service` on both routers | Project table present each time, guest still blocked from the routers and the LAN |
| `networkctl reconfigure` and a systemd-networkd restart on both routers | Policy rule and fallback route kept |
| Flush the gateway ruleset by hand and stop transit | No guest packet on the LAN or the home uplink. The guest could connect to the gateway itself until the policy was restored |
| Cold start of all four systems at once | Everything recovered without manual steps |
| [Recovery](../docs/operations.md#after-firewall-or-network-changes) and [removal](../docs/operations.md#remove-the-project) commands | Policy restored. After removal no project files, rules, routes or tables were left |

The lab did not include Proxmox, physical network cards, a cloud provider or real Wi-Fi.

## Hardware acceptance

Repeat the [seven field checks](network-audit.md) on an independent deployment. Record the revision, operating systems, observed behavior, outage recovery and any deviations. Keep live addresses, keys and packet captures out of Git.
