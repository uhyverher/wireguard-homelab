# WireGuard Homelab

[![Configuration checks](https://github.com/uhyverher/wireguard-homelab/actions/workflows/check.yml/badge.svg)](https://github.com/uhyverher/wireguard-homelab/actions/workflows/check.yml)

Send a virtual machine's internet traffic out through your own VPS, and keep that machine offline if the tunnel breaks. No VPN software runs inside the machine.

**Who it is for** — People with a homelab and basic Linux networking experience who want some VMs to use a VPS address and never fall back to the home connection.

**Why a separate network path** — A VPN client inside a VM can be stopped, misconfigured or bypassed from that VM. Here the VM is an ordinary DHCP client. Keys, routes and firewall rules live on other machines, and the firewall keeps the VM away from them.

**Why two tunnels** — The first link takes traffic from the VM host to a small relay on your LAN. The second takes it from the relay to the VPS. The host never holds the VPS key and the relay blocks access to your LAN a second time. The price is one more machine to maintain and a little latency. If you do not need that split, a single tunnel is simpler.

[Choose your setup](docs/platforms.md) · [Install](docs/install.md) · [File map](docs/files.md) · [Design](docs/architecture.md) · [Test results](tests/network-audit.md) · [Recovery and removal](docs/operations.md) · [Po polsku](docs/start-pl.md)

## How it works

```mermaid
flowchart TB
    C["Management computer"] -. "Private SSH" .-> G["Gateway"]
    C -. "SSH via gateway" .-> U["Guest VM"]
    U -->|"Isolated network · DHCP"| G
    G -->|"wg-transit · UDP 51822"| R["Relay"]
    R -->|"wg-egress · UDP 51821"| V["VPS · SNAT"]
    V --> I["Internet"]
    G -. "Transit removed" .-> F["Unreachable route"]
    R -. "Egress removed" .-> F
```

The guest has one network adapter. The gateway accepts its traffic on an isolated interface and routes it into the first tunnel. The relay decrypts the packets and sends them through the second tunnel. Only the VPS replaces the guest source address. SSH administration uses a separate path.

Guests can reach public internet destinations and other guests on their segment. This design does not isolate hostile workloads from one another and does not provide anonymity. Read the [security boundaries](SECURITY.md) before deploying.

## What you need

| Role | What you can use | What you install |
|---|---|---|
| Guest | Any system with DHCP. The included check runs on Linux. | Nothing |
| `gateway` | A Linux VM with two NICs, or a Linux virtualization host such as Proxmox | DHCP, firewall, policy routing and the first tunnel |
| `relay` | A separate Linux VM, mini PC or Raspberry Pi | Both tunnels, forwarding rules and TCP MSS adjustment |
| `vps` | Linux server with a static public IPv4 on its own interface | Second tunnel, forwarding and source NAT |
| Management computer | Windows, macOS or Linux | OpenSSH client. Tailscale is optional if you already have private access. |

No routing hardware? Use two local Linux VMs and a VPS. The install commands target Debian 12 or later and Ubuntu 22.04 or later. See [compatibility](docs/platforms.md) for the exact requirements and what has been tested.

## Try it without changing your network

Run on Linux with Git, Bash and Python 3.10 or later, as a normal user.

```bash
git clone https://github.com/uhyverher/wireguard-homelab.git
cd wireguard-homelab
python3 -m unittest discover -s tests -v
python3 scripts/stage.py --help
```

## Install

You need a working console on every machine and a backup of each one before you start.

1. [Choose a layout](docs/platforms.md#gateway-layouts) and keep the guests disconnected.
2. Describe your network in one file, [site.json](configs/site.json.example).
3. [Create keys](docs/install.md#3-keys) on each machine and exchange only the public ones.
4. [Generate and check](docs/install.md#4-stage-and-check) the configuration. Nothing changes on the system until you run the installer.
5. [Start the services](docs/install.md#5-activate-in-order) in order, VPS → relay → gateway.
6. [Connect one guest](docs/install.md#6-first-guest) and test it, including with a tunnel switched off.

The [install guide](docs/install.md) has every command. Use dedicated systems for the gateway and relay, because both change global IPv4 forwarding and the relay drops all unrelated forwarded traffic. [Removal](docs/operations.md#remove-the-project) is documented too.

### Example addresses

You set all of these in `site.json`. The project subnets can stay as they are unless they overlap with a network you already use.

| Component | Example | Set by |
|---|---|---|
| Gateway and relay on the LAN | `172.22.64.36` and `172.22.64.84` | `GATEWAY_LAN`, `RELAY_LAN` |
| Guest network | `10.86.10.0/24`, gateway `10.86.10.1` | `GUEST_NET` |
| First tunnel | `10.86.20.1 ↔ 10.86.20.2` | `TRANSIT_NET` |
| Second tunnel | `10.86.30.2 → 10.86.30.1` | `EGRESS_NET` |
| VPS | `198.51.100.46`, a documentation address that is rejected on purpose | `VPS_IP` |

## Engineering decisions

| Problem | Implementation | How I checked it |
|---|---|---|
| A removed tunnel can leave the home route available | Policy rules send guest traffic to table 177. A metric 100 tunnel route takes priority over an unreachable default at 32767 | Stopping egress produced an unreachable response from the relay. Stopping transit produced one from the gateway. [Tests 03–04](tests/network-audit.md#03-egress-down) |
| The public IP alone says little about the path | Keep the guest source address intact until SNAT on the VPS | Matched DNS queries and replies at the VPS, then compared captures on both LAN interfaces. [Tests 02 and 06](tests/network-audit.md#06-transport) |
| Hosts and guests can start in the wrong order | Load the firewall and fallback before enabling forwarding. Make tunnel services depend on that unit | Verified services and guest egress after sequential restarts. [Test 07](tests/network-audit.md#07-restarts) |
| Other network services can discard the policy | Reload the firewall table with `nftables.service`. Tell systemd-networkd to keep foreign rules and routes | Restarted and reconfigured both services in the [install lab](tests/README.md#install-lab) |
| Encapsulation reduces the available packet size | Advertise MTU 1380 and cap IPv4 TCP MSS at 1340 on the relay | These are settings for this path. Measure again on a different uplink. [Rationale](docs/architecture.md#why-this-routing-design) |

## Test results

**Original hardware.** Seven checks on one deployment with a Linux guest, Proxmox, a Raspberry Pi and a Linux VPS.

| ID | Result | Evidence |
|---|---|---|
| [01](tests/network-audit.md#01-egress) | PASS · address and IPv6 baseline | VPS IPv4 returned, no IPv6 default or successful IPv6 request |
| [02](tests/network-audit.md#02-dns) | PASS · DNS path | Two queries and two replies at the VPS, no matching plain DNS observed on the relay's Wi-Fi |
| [03](tests/network-audit.md#03-egress-down) | PASS · egress stopped | Relay returned unreachable, HTTPS failed |
| [04](tests/network-audit.md#04-transit-down) | PASS · transit stopped | Gateway returned unreachable, HTTPS timed out |
| [05](tests/network-audit.md#05-infrastructure) | PASS · infrastructure access | Five selected TCP connections failed |
| [06](tests/network-audit.md#06-transport) | PASS · physical transport | 10/10 replies, 33.707 ms mean RTT, no direct ICMP to the test address in the selected captures |
| [07](tests/network-audit.md#07-restarts) | PASS · sequential restarts | Services, routes and guest egress recovered |

**Every push.** [CI](.github/workflows/check.yml) builds five temporary network namespaces, routes a guest through two real WireGuard links, removes each tunnel in turn and checks that no guest packet reaches the home uplink. It runs with a bridge and with a dedicated NIC, using different subnets each time. The [test guide](tests/README.md) explains how to run it and what it does not cover.

These templates were reconstructed from the original build. Installing them from scratch on independent physical hardware has not been tested yet. If you do it, a report in an issue is welcome.

## Repository structure

| Location | What to open |
|---|---|
| [configs](configs) | [site.json.example](configs/site.json.example), [ssh_config.example](configs/ssh_config.example) and templates for the [gateway](configs/gateway), [relay](configs/relay) and [VPS](configs/vps) |
| [scripts](scripts) | [Stage](scripts/stage.py) · [Validate](scripts/validate.sh) · [Install on fresh nodes](scripts/install-new.sh) · [Guest check](scripts/guest-check.sh) |
| [docs](docs) | [Platforms](docs/platforms.md) · [Install](docs/install.md) · [Files](docs/files.md) · [Design](docs/architecture.md) · [Operations](docs/operations.md) |
| [tests](tests) | [Field report](tests/network-audit.md) · [Test guide](tests/README.md) · [Two-tunnel test](tests/network_smoke.py) |

Files ending in `.in` are templates. Files ending in `.example` are references to adapt by hand.

## Author

**Pawel Kuczynski** ([@uhyverher](https://github.com/uhyverher))

I configured the physical lab and ran the field checks. I used AI assistance to develop scripts, reconstruct configuration templates and organize the documentation. The [field report](tests/network-audit.md) separates the original observations from what CI can reproduce.

Questions and problems are welcome in the issues. Remove real addresses and keys first. Report vulnerabilities [privately](SECURITY.md#report-a-vulnerability).

## License

[MIT](LICENSE)

## References

[WireGuard quick start](https://www.wireguard.com/quickstart/) · [wg-quick](https://manpages.debian.org/trixie/wireguard-tools/wg-quick.8.en.html) · [Policy rules](https://manpages.debian.org/trixie/iproute2/ip-rule.8.en.html) · [Routes](https://manpages.debian.org/trixie/iproute2/ip-route.8.en.html) · [nftables](https://manpages.debian.org/trixie/nftables/nft.8.en.html) · [dnsmasq](https://manpages.debian.org/trixie/dnsmasq-base/dnsmasq.8.en.html) · [UFW](https://manpages.debian.org/trixie/ufw/ufw.8.en.html) · [OpenSSH](https://man.openbsd.org/ssh_config)
