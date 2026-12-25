# Installation on fresh hosts

[Overview](../README.md) · [Destination paths](files.md) · [Recovery and removal](operations.md)

Start with the [compatibility and layout guide](platforms.md). Use a root Bash shell on each of three dedicated Linux nodes. Use a normal account on the management computer. A DHCP guest needs no project services. Only the optional Linux test runs inside the guest.

| Role | Run on | What changes |
|---|---|---|
| `gateway` | Linux VM with two NICs or Linux host with private bridge | DHCP on the guest network, firewall, forwarding policy, transit tunnel |
| `relay` | Separate Linux VM, mini PC or Raspberry Pi | Two WireGuard links, filtering and forwarding policy |
| `vps` | Public Linux server | Egress tunnel, SNAT, forwarding and manually reviewed firewall |

Use the same revision on each node. Install Git if missing with `apt-get install git`. Run the commands from the repository root. Never transfer a populated staging directory between machines.

```bash
git clone https://github.com/uhyverher/wireguard-homelab.git
cd wireguard-homelab
git rev-parse --short HEAD
```

## 1. Preflight

Use a maintenance window. Keep existing guests offline while provisioning a new gateway. Establish local or provider console access first. Back up the current network configuration, firewalls, SSH settings, sysctls and systemd overrides to private storage. Record which services and forwarding settings were enabled. A guest snapshot cannot restore a host firewall.

```bash
ip -br address
ip -4 route
ip -4 rule
ip -4 route show table 177
sysctl net.ipv4.ip_forward
systemctl list-unit-files 'wg-quick@*'
nft list tables
```

A missing table 177 is normal on a fresh machine. Stop if that table, priorities 1001/1002, the tunnel names, DHCP service, or project tables already belong to another configuration. Check for overlapping LAN, guest, VPN and cloud networks. Review the [global effects](../SECURITY.md) before sharing these hosts with Docker, other VPNs or routers. Check the [minimum versions](platforms.md#linux-requirements).

On each node, install the common packages and create a private working area. On Proxmox, review the package transaction and cancel if it proposes removing Proxmox components.

```bash
apt-get update
apt-get install --no-install-recommends python3 wireguard-tools iproute2 procps nftables tcpdump
install -d -m 0700 /root/homelab /root/homelab/keys
cp -n configs/site.json.example /root/homelab/site.json
chmod 0600 /root/homelab/site.json
```

| Run on | Additional packages |
|---|---|
| Gateway | `apt-get install --no-install-recommends dnsmasq-base` |
| Relay | No additional package for this profile |
| VPS | `apt-get install --no-install-recommends iptables ufw` |

Edit `/root/homelab/site.json` on each node. Use the same nine values everywhere. Find device names with `ip -br address`. Verify uplinks with `ip -4 route show default`.

| Field | Set to |
|---|---|
| `GATEWAY_LAN` | Stable gateway address on the LAN shared with the relay |
| `GUEST_NIC` | Isolated gateway interface, e.g. `ens19` in a VM or `vmbr1` on a host. Never the LAN uplink. |
| `RELAY_LAN` | Stable relay address on that same private /24 |
| `RELAY_NIC` | Relay interface receiving the first tunnel, e.g. `enp1s0` or `wlan0` |
| `VPS_IP` | Static public IPv4 directly assigned to the VPS. The documentation example deliberately fails validation. |
| `WAN` | Internet-facing interface on the VPS, e.g. `ens3` |
| `GUEST_NET` | Private /24 for the guests. The gateway takes `.1` and DHCP hands out `.40` to `.180`. |
| `TRANSIT_NET` | Private /30 for the first tunnel. The gateway takes the first address and the relay the second. |
| `EGRESS_NET` | Private /30 for the second tunnel. The VPS takes the first address and the relay the second. |

The gateway and relay must be two distinct hosts on one private /24. Reserve both LAN addresses. Keep the three project subnets from the example unless you already use them, for instance in another VPN. The generator rejects subnets that overlap with each other or with that LAN. It cannot see your other networks, so compare them with `ip -4 route` on every node.

## 2. Network and management

### Choose one gateway layout

**Linux VM** — Follow [layout A](platforms.md#gateway-layouts). Once the isolated adapter has `10.86.10.1/24`, skip the bridge instructions below. Permit DHCP requests on that adapter from UDP 68 to 67 in any additional firewall. Allow return traffic for outbound WireGuard. Confirm the virtual switch is private.

**Linux host bridge (Proxmox example)**

Keep `vmbr0`, its physical uplink and default gateway intact. In **Node → System → Network → Create → Linux Bridge**, set name `vmbr1`, IPv4/CIDR `10.86.10.1/24`, autostart on, bridge ports empty and gateway empty. Do not add a physical NIC or an IPv6 gateway. Review pending changes against [proxmox-interfaces.example](../configs/gateway/proxmox-interfaces.example) and apply only the intended bridge change from a console. Never replace the complete interfaces file with the excerpt.

```bash
ip -br address show dev vmbr1
ip -4 route show default
bridge link show master vmbr1
```

Preserve the Proxmox firewall and its trusted management sources. If host input is restricted, add an inbound **ACCEPT** rule on `vmbr1` for UDP source port 68 to destination 67 ahead of drops. Check VM-level DHCP permissions too. Replies to outbound WireGuard traffic must be allowed. Do not expose TCP 8006 or SSH to the public internet.

### Management computer

Follow the [OpenSSH instructions for your OS](platforms.md#management-computer). If using Tailscale, join the computer and gateway to a private tailnet and restrict access to trusted devices. Confirm `tailscale status` and `tailscale ip -4` on the gateway. A trusted private LAN or independent console can also provide management.

Merge [ssh_config.example](../configs/ssh_config.example) into your client configuration without overwriting existing entries. If you need a new key, use `ssh-keygen -t ed25519`, select a new filename and a passphrase, and update `IdentityFile`. Copy only the public key to the gateway. Test `ssh lab-gateway` from a second session. Verify fingerprints independently and keep your console open. Guest SSH becomes available after step 6 if configured.

## 3. Keys

Create the following pairs on their own hosts. The block refuses to replace an existing key. Set `role` to exactly one of `vps`, `relay` or `gateway` first. Keep that value for step 4.

```bash
role=relay  # change per machine
(
  set -euo pipefail
  umask 077
  cd /root/homelab/keys
  make_pair() {
    if [[ -e "$1.key" || -e "$2.pub" ]]; then
      echo "Key already exists. Review it before continuing." >&2
      exit 1
    fi
    wg genkey > "$1.key"
    wg pubkey < "$1.key" > "$2.pub"
  }
  case "$role" in
    gateway) make_pair transit gateway-transit ;;
    relay) make_pair transit relay-transit; make_pair egress relay-egress ;;
    vps) make_pair egress vps-egress ;;
    *) exit 1 ;;
  esac
)
```

Exchange and verify these **public** files over authenticated channels. Put the received files under `/root/homelab/keys/` on the recipient. Each relay tunnel uses a different key.

| Host | Private files kept here | Public files to receive |
|---|---|---|
| Gateway | `transit.key` | `relay-transit.pub` |
| Relay | `transit.key`, `egress.key` | `gateway-transit.pub`, `vps-egress.pub` |
| VPS | `egress.key` | `relay-egress.pub` |

## 4. Stage and check

Run on each node. Use a new output directory for each attempt. The generator creates a private directory with an `etc/` subtree. It validates field formats. Only the operator can verify the actual peer identities and addresses.

```bash
echo "$role"
out="/root/staged-$role"
python3 scripts/stage.py "$role" --site /root/homelab/site.json \
  --keys /root/homelab/keys --out "$out" &&
bash scripts/validate.sh "$out" "$role"
```

The role selects an exact inventory of 9 gateway files, 9 relay files or 2 VPS files. Missing, empty, unexpected and symlinked files are rejected. The installer repeats validation before copying. Review the paths and files locally. Do not share rendered WireGuard files, shell traces or screenshots of private keys. `wg-quick strip` checks preprocessing only. The validator also invokes available role-specific nftables, dnsmasq and systemd checks. Investigate every failure before continuing.

For a **fresh node only**, copy the approved files and reload systemd. The installer refuses existing destination files. On the gateway it also checks that the staged DHCP interface is up, has only the required IPv4 address and carries no default route. Confirm virtual switch membership manually. It does not merge or back up configurations, change the bridges, enable UFW or start services. An interrupted copy may be partial. Keep a record of the installed paths.

```bash
bash scripts/install-new.sh "$out" "$role" && systemctl daemon-reload
```

On the gateway and relay, also apply the systemd-networkd setting. It stops networkd from deleting the policy rule and fallback route. The command does nothing on hosts that do not run networkd.

```bash
systemctl try-restart systemd-networkd.service
```

If a host already runs this design, leave the installer alone. Compare its live settings with the [file map](files.md) offline. Replacement of a project firewall table would discard local extensions to that table.

## 5. Activate in order

Run each block only on the indicated role. If you changed the project subnets in `site.json`, expect your own values in the output.

### A. VPS

**Keep a working provider console open.** Verify that the provider firewall permits your SSH port and inbound UDP 51821. These steps assume an inactive UFW on a new, dedicated VPS and direct access via a stable IPv4 SSH client. For existing firewalls or a bastion, review your management path and merge only the required changes. Never reset existing rules.

Run this preflight in a root Bash session reached by SSH. It reads the live SSH source and server port and stops if they are missing or invalid. Confirm the printed source and port against the access you intend to keep. This block only prepares rules on an inactive UFW. It cannot enable it.

```bash
(
  set -euo pipefail
  export LC_ALL=C
  [[ "$(ufw status)" == "Status: inactive" ]] || { echo "Review active UFW manually"; exit 1; }
  read -r client client_port server ssh_port <<< "${SSH_CONNECTION:?Use a direct SSH session}"
  python3 - "$client" "$ssh_port" <<'CHECK'
from ipaddress import IPv4Address
import sys
IPv4Address(sys.argv[1])
if not sys.argv[2].isdecimal() or not 1 <= int(sys.argv[2]) <= 65535:
    raise SystemExit("Invalid SSH port")
CHECK
  site() { python3 -c 'import json, sys; print(json.load(open("/root/homelab/site.json"))[sys.argv[1]])' "$1"; }
  WAN=$(site WAN)
  GUEST_NET=$(site GUEST_NET)
  ip -4 address show dev "$WAN"
  printf 'Preserve SSH from %s to TCP port %s\n' "$client" "$ssh_port"
  read -r -p 'Type REVIEWED after checking the SSH source and console access: ' answer
  [[ "$answer" == REVIEWED ]] || exit 1
  ufw allow from "$client" to any port "$ssh_port" proto tcp
  ufw allow in on "$WAN" proto udp to any port 51821
  ufw route allow in on wg-egress out on "$WAN" from "$GUEST_NET"
  ufw default deny incoming
  ufw default deny routed
  ufw default allow outgoing
  ufw show added
)
```

**Stop if the block failed or the SSH rule is missing.** A changing client IP can lock you out later. Confirm your source is stable or arrange another trusted administrative path first. Review `ufw show added` from the console. Only after verifying the SSH rule, run `ufw enable` interactively in the provider console. Keep that console open. Open a **new** SSH session and confirm `ufw status verbose` shows the expected rules. If the new connection fails, use the console to restore the previous policy before proceeding.

Once the fresh SSH connection works, start egress.

```bash
sysctl -p /etc/sysctl.d/90-homelab-egress.conf
systemctl enable --now wg-quick@wg-egress.service
ip -4 route show 10.86.10.0/24
iptables -t nat -S POSTROUTING
ufw status verbose
```

Expect a route through `wg-egress` and one scoped SNAT rule. The VPS uses automatic WireGuard routes. Confirm the effective forwarding setting again after UFW reloads or reboots.

### B. Linux relay

Allow UDP 51822 from the gateway LAN address at any additional relay firewall. The relay initiates outbound UDP 51821. Check that the normal LAN route remains intact.

```bash
systemctl enable --now homelab-relay.service &&
systemctl enable --now wg-quick@wg-egress.service wg-quick@wg-transit.service
ip -4 rule show
ip -4 route show table 177
ip -4 route show 10.86.10.0/24
nft list tables
wg show wg-egress latest-handshakes
```

Expect rule 1002, a preferred `wg-egress` route, the unreachable fallback and a guest return route over `wg-transit`.

### C. Linux gateway

```bash
systemctl enable --now homelab-gateway.service &&
systemctl enable --now wg-quick@wg-transit.service homelab-dhcp.service
ip -4 rule show
ip -4 route show table 177
nft list table inet homelab_gateway
wg show wg-transit latest-handshakes
systemctl is-active homelab-dhcp.service
```

Expect rule 1001 and two routes in table 177. The preferred default must use `10.86.20.2` on `wg-transit`. Check both peers after traffic starts. A zero handshake timestamp means the peer has not completed a handshake.

## 6. First guest

Use a test VM with one virtual NIC on the isolated network you prepared. Keep its firewall enabled. Choose automatic IPv4 via DHCP and no IPv6 default route for this profile. Use the hypervisor console during tests. A lease should fall within `10.86.10.40–180`, with gateway `10.86.10.1`, Cloudflare DNS and requested MTU 1380. The guest may ignore DHCP options, so inspect its actual values. On Windows or macOS use the [manual checks](platforms.md#manual-guest-checks). On Linux copy only `scripts/guest-check.sh` to the guest or use a clean checkout. The following commands assume the checkout root and work in Bash and Zsh, the default shell on Kali.

```bash
ip -br address
ip link
ip -4 route
ip -6 route
cat /etc/resolv.conf
```

Then run the check with the public IPv4 of your VPS in place of the example address.

```bash
bash scripts/guest-check.sh 198.51.100.46
```

The guest check needs Bash, iproute2, curl, getent and trusted CA certificates. It contacts ipify over IPv4, probes a [numeric Cloudflare IPv6 address](https://developers.cloudflare.com/1.1.1.1/ip-addresses/) over HTTPS and resolves two example domains. The IPv6 probe needs no DNS. See the [curl exit codes](https://curl.se/docs/manpage.html#EXIT-CODES).

| Exit | Meaning |
|---|---|
| 0 · PASS | Expected IPv4, no listed IPv6 default, IPv6 connect failed with code 7 and both example names resolved |
| 1 · FAIL | Unexpected IPv4, a listed IPv6 default or a successful IPv6 HTTPS request |
| 2 · INCONCLUSIVE | A required observation failed, such as a route query error, resolver failure or timeout |

A failed connect to one endpoint cannot establish complete IPv6 isolation. The historical field check used a different IPv6 destination. Keep the results separate.

From your management computer, update the guest lease and run `ssh lab-guest` if applicable. Complete the [seven field checks](../tests/network-audit.md) before accepting the build. Retain private backups and protect or remove redundant staging copies.
