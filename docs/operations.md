# Operations and recovery

[Install](install.md) · [File map](files.md) · [Acceptance tests](../tests/network-audit.md)

## Read-only checks

Use a separate management path. Start with the first failing hop. Keep results with endpoint or peer identifiers private.

| Symptom | First observation | Follow-up |
|---|---|---|
| No guest lease | Gateway `systemctl status homelab-dhcp` | Check `journalctl -u homelab-dhcp -b`, UDP 68→67, guest adapter and `GUEST_NIC` |
| No route out | Gateway and relay `ip -4 rule show` and `ip -4 route show table 177` | Verify preferred and unreachable defaults. Leave the fallback in place |
| Transit idle | Gateway `wg show wg-transit latest-handshakes` | Check the relay LAN lease, 51822 permission and keys |
| Egress idle | Relay `wg show wg-egress latest-handshakes` | Confirm VPS address, provider firewall, UDP 51821 and key pairing |
| Handshakes work but egress fails | VPS `iptables -t nat -S POSTROUTING` | Verify public NIC, forwarding, UFW route rule and guest return route |
| Some HTTPS sessions stall | Guest `ip link`, Relay `nft list chain inet homelab_relay clamp_mss` | Inspect DHCP MTU, MSS counters and actual path MTU |
| DNS alone fails | Guest `getent ahostsv4 example.org` | Repeat [DNS observation](../tests/network-audit.md#02-dns) at both hops |
| Computer cannot reach guest | `ssh -G lab-guest`, then `ssh lab-gateway` | Check the current guest lease, SSH service and permitted source on the guest |
| Service fails at boot | `systemctl --failed` | Inspect `journalctl -b -u homelab-gateway` or `journalctl -b -u homelab-relay` |

A working handshake proves neither correct NAT nor successful DNS. Do not use `wg showconf` or paste raw configs into issues.

## After firewall or network changes

Services can report `active` while part of the policy is missing. Check the live state on the gateway and the relay after changing firewall rules, network settings or sysctls, and after system upgrades.

```bash
nft list tables | grep homelab
ip -4 rule show | grep 'lookup 177'
ip -4 route show table 177
sysctl net.ipv4.ip_forward
```

Expect one project table, one rule, a tunnel default plus an unreachable default, and forwarding set to 1. If anything is missing, restart the base unit and make sure the services that depend on it are running.

```bash
# Gateway
systemctl restart homelab-gateway.service
systemctl start wg-quick@wg-transit.service homelab-dhcp.service
```

```bash
# Relay
systemctl restart homelab-relay.service
systemctl start wg-quick@wg-egress.service wg-quick@wg-transit.service
```

Guests can stay offline for up to half a minute until WireGuard completes new handshakes.

| Action | Effect |
|---|---|
| `systemctl restart nftables` or `reload` | The project table is loaded again automatically |
| `nft flush ruleset`, or running `/etc/nftables.conf` by hand | The project table is lost. Guests can reach the gateway itself. Use the commands above |
| `netplan apply` or `networkctl reconfigure` | Rule and fallback stay in place with the installed networkd setting |
| `sysctl --system` | Forwarding returns to 0 and guests go offline. Use the commands above |

## Remove the project

Use a console and the notes from [preflight](install.md#1-preflight). These commands assume a dedicated installation made with this guide. Disconnect the guests first, because they lose internet access. Then work in the order gateway → relay → VPS.

**Gateway**

```bash
systemctl disable --now homelab-dhcp.service wg-quick@wg-transit.service homelab-gateway.service
rm /etc/systemd/system/homelab-dhcp.service /etc/systemd/system/homelab-gateway.service
rm /etc/systemd/system/wg-quick@wg-transit.service.d/10-homelab.conf
rm /etc/systemd/system/nftables.service.d/10-homelab.conf
rm /etc/systemd/networkd.conf.d/10-homelab.conf /etc/sysctl.d/90-homelab.conf
rm /etc/homelab/dhcp.conf /etc/homelab/gateway-firewall.nft /etc/wireguard/wg-transit.conf
rm -r /var/lib/homelab-dhcp
systemctl daemon-reload
ip -4 rule del pref 1001
ip -4 route flush table 177
nft delete table inet homelab_gateway
```

**Relay**

```bash
systemctl disable --now wg-quick@wg-transit.service wg-quick@wg-egress.service homelab-relay.service
rm /etc/systemd/system/homelab-relay.service
rm /etc/systemd/system/wg-quick@wg-transit.service.d/10-homelab.conf
rm /etc/systemd/system/wg-quick@wg-egress.service.d/10-homelab.conf
rm /etc/systemd/system/nftables.service.d/10-homelab.conf
rm /etc/systemd/networkd.conf.d/10-homelab.conf /etc/sysctl.d/90-homelab.conf
rm /etc/homelab/relay-firewall.nft /etc/wireguard/wg-transit.conf /etc/wireguard/wg-egress.conf
systemctl daemon-reload
ip -4 rule del pref 1002
ip -4 route flush table 177
nft delete table inet homelab_relay
```

**VPS**

```bash
systemctl disable --now wg-quick@wg-egress.service
rm /etc/wireguard/wg-egress.conf /etc/sysctl.d/90-homelab-egress.conf
sysctl -w net.ipv4.ip_forward=0
iptables -t nat -S POSTROUTING
ufw status numbered
```

The SNAT rule should be gone. Delete only the project rules for UDP 51821 and for `wg-egress` with `ufw delete NUMBER`, highest number first. Keep your SSH rule.

**Afterwards on every node**

1. If forwarding was on before the installation, for example for Docker or another router, set it back with `sysctl -w net.ipv4.ip_forward=1`.
2. Restore the guest interface or bridge only if it was created for this project.
3. Delete the keys and generated files in `/root/homelab` and `/root/staged-*` once you no longer need them.
4. Reboot in a maintenance window and confirm management access from a second session.

## Updating an existing node

Create a fresh staging directory and compare each destination locally. Review changes in firewall hooks, rule priorities, routing defaults and keys. Never run two DHCP servers on the guest network. Loading the supplied nftables file replaces the project's named tables. Merge any local additions first. Schedule changes that require tunnel or base restarts. Repeat the affected audit checks and document results under a new revision.
