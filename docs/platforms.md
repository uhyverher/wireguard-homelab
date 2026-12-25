# Choose a deployment

[Overview](../README.md) · [Installation](install.md) · [What CI tests](../tests/README.md)

A role describes what a machine does. Only the gateway, relay and VPS run the Linux networking services. A computer used to administer them can run a different OS.

## Compatibility by role

| System | Management computer | Guest | Gateway, relay or VPS |
|---|---|---|---|
| Linux | OpenSSH | DHCP and Linux check script with dependencies | Yes with the Linux requirements below |
| Windows | OpenSSH Client in PowerShell | DHCP expected, manual checks only | No native installation. Use separate Linux VMs for local roles. |
| macOS | OpenSSH in Terminal | DHCP expected where supported by your virtualization platform, manual checks only | No native installation. Use separate Linux VMs for local roles. |

**Evidence.** The field report covers a Linux guest and Linux routing nodes, with a macOS management computer. CI runs the parsers and the network test on Debian 12, Debian 13, Ubuntu 22.04 and Ubuntu 24.04. The [install lab](../tests/README.md#install-lab) followed the install guide on Ubuntu 24.04 with systemd. Windows and macOS guests and a fresh installation on physical hardware or Proxmox have not been tested. The Windows and macOS examples below are manual checks. They do not reproduce the Linux audit.

### Linux requirements

- **Guest** — Enable automatic IPv4 and DNS on one isolated adapter. Kali Linux, Ubuntu, Debian, Fedora and other Linux distributions can use this path. The optional check needs Bash, iproute2, curl, CA certificates and `getent ahostsv4`. On Kali or Ubuntu, install missing tools with `sudo apt install bash iproute2 curl ca-certificates libc-bin`. The guest does not run the installer.
- **All routing nodes** — Use dedicated Linux systems with root access, systemd, Python 3.10+, Bash, iproute2, kernel WireGuard, `wg-quick` and nftables 1.0.2 or later. The commands and service paths target Debian 12 or later, Ubuntu 22.04 or later and systems based on them, such as Proxmox VE and Raspberry Pi OS. A Raspberry Pi running a compatible Linux image can be the relay. The templates contain no CPU-specific binaries.
- **Gateway** — Requires dnsmasq with DHCP support, `nobody:nogroup` and an isolated guest interface. A host bridge or a second NIC in a VM works with the same templates.
- **VPS** — Requires iptables with SNAT, UFW for the documented firewall procedure, inbound UDP 51821, IP forwarding and a static public IPv4 assigned to the named interface. A NAT-only cloud instance needs a different egress setup.
- **Other Linux distributions** — Check package names, unit paths, service users, firewall ownership and kernel features. For example, a Fedora guest can use the network without any change to the routing nodes. Installing the routing services directly on Fedora requires a separate review of firewalld, SELinux, executable paths and packages. Windows WSL and unprivileged containers are outside this deployment guide.

## Gateway layouts

Choose exactly one layout. Set `GUEST_NIC` to the interface **inside the gateway** that faces the isolated guest network. It must have `10.86.10.1/24`, no default route and no competing DHCP server.

### A. Dedicated Linux VM

Use a hypervisor that provides a private virtual switch with no physical uplink, automatic NAT, host IP or built-in DHCP. Name that network `lab-private`. Leave the guest disconnected until the firewall and both tunnels are ready.

| Machine | Adapter | Attach to | Configuration |
|---|---|---|---|
| Gateway VM | 1, e.g. `ens18` | LAN shared with the relay | Stable `GATEWAY_LAN`, normal default route |
| Gateway VM | 2, e.g. `ens19` | `lab-private` | `10.86.10.1/24`, no gateway. Set `GUEST_NIC` to `ens19`. |
| Relay VM or physical relay | LAN, e.g. `enp1s0` | Same LAN as gateway adapter 1 | Stable `RELAY_LAN`, normal default route. Set `RELAY_NIC` to `enp1s0`. |
| Guest VM | Only adapter | `lab-private` | DHCP after activation |

For the example VM layout, the private copy of [site.json.example](../configs/site.json.example) has this shape. Replace every example value for your site. The placeholder VPS address cannot be deployed.

```json
{
  "GATEWAY_LAN": "172.22.64.36",
  "GUEST_NIC": "ens19",
  "RELAY_LAN": "172.22.64.84",
  "RELAY_NIC": "enp1s0",
  "VPS_IP": "198.51.100.46",
  "WAN": "ens3",
  "GUEST_NET": "10.86.10.0/24",
  "TRANSIT_NET": "10.86.20.0/30",
  "EGRESS_NET": "10.86.30.0/30"
}
```

The two local roles can share one physical machine as separate VMs. The guest is a third VM. Only the guest and the gateway's second adapter attach to `lab-private`. Remove default hypervisor NAT adapters from the guest. The VPS remains a separate Linux server.

On the gateway console, match NICs by MAC address against the hypervisor. Check `ip -br link` and `ip -4 route`. Then configure the private adapter with the tool that already manages the network on that VM. Never configure a device through two managers. Replace `ens19` with the verified private device.

**Debian with ifupdown** — Add only this stanza to an included interfaces file and run `ifup ens19`.

```text
auto ens19
iface ens19 inet static
    address 10.86.10.1/24
```

**Ubuntu with Netplan** — Create `/etc/netplan/60-homelab.yaml` with this content.

```yaml
network:
  version: 2
  ethernets:
    ens19:
      addresses: [10.86.10.1/24]
      dhcp4: false
      dhcp6: false
      accept-ra: false
      link-local: []
```

Run these commands from the console. `netplan try` restores the old settings unless you confirm the new ones.

```bash
chmod 600 /etc/netplan/60-homelab.yaml
netplan try
```

**NetworkManager or systemd-networkd** — Set the same manual address. Disable automatic DNS, router advertisements and default routes on this adapter.

Verify the result from the console.

```bash
ip -br -4 address show dev ens19
ip -4 route show default
ip -6 route show default
```

Check that no default uses `ens19`. Preserve the management route on the LAN adapter. The installer checks the guest address and default routes. It cannot verify virtual switch membership. Continue at [network and management](install.md#2-network-and-management).

### B. Host bridge

Use a Linux virtualization host with a private bridge, e.g. `vmbr1`. Assign `10.86.10.1/24` to that bridge on the host. Connect only guest adapters to it. Set `GUEST_NIC` to its name. [Proxmox instructions](install.md#2-network-and-management) describe this option. Do not run the gateway VM from layout A on the same segment.

## Management computer

Use an existing private management path or [Tailscale](https://tailscale.com/download) on the computer and gateway. The [SSH example](../configs/ssh_config.example) uses standard [OpenSSH ProxyJump](https://man.openbsd.org/ssh_config#ProxyJump). Change both usernames, the key path, the gateway name and the guest lease. Keep the private keys on your computer. Place the gateway public key in the selected gateway account's authorized keys using a trusted console. Authenticate to the guest with its own account.

| Client | Config file | Check before connecting |
|---|---|---|
| Linux or macOS | `~/.ssh/config` | `ssh -V` and `ssh -G lab-guest` |
| [Windows OpenSSH Client](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh-server-configuration) | `%USERPROFILE%\.ssh\config` (no extension) | In PowerShell, `Get-Command ssh` then `ssh -G lab-guest` |

If `ssh` is missing on Windows, install the **OpenSSH Client** optional feature. Use a current client that understands `ProxyJump`. Verify host fingerprints independently. Run `ssh lab-gateway` first. After guest setup, `ssh lab-guest` needs a running guest SSH server, a guest firewall that permits the gateway source and TCP forwarding permission on the gateway. These steps are optional for guest internet access.

## Manual guest checks

Compare the DHCP address, gateway, DNS and public address against the [expected values](install.md#6-first-guest). Stop if another adapter supplies a default route or the public address differs from the VPS. A failed request alone proves nothing about isolation.

**Windows PowerShell**

```powershell
Get-NetIPConfiguration
Get-NetRoute -DestinationPrefix '0.0.0.0/0'
Get-NetRoute -DestinationPrefix '::/0' -ErrorAction SilentlyContinue
Resolve-DnsName example.org -Type A
curl.exe -q -4 --noproxy "*" --max-time 10 https://api.ipify.org
```

**macOS Terminal**

```bash
ifconfig
netstat -rn -f inet
netstat -rn -f inet6
scutil --dns
dscacheutil -q host -a name example.org
curl -q -4 --noproxy '*' --max-time 10 https://api.ipify.org
```

On Linux follow [the guest test](install.md#6-first-guest). To verify tunnel outages and packet paths, use a disposable Linux guest and the [field procedure](../tests/network-audit.md).
