# How one packet crosses the network

[Overview](../README.md) · [Field report](../tests/network-audit.md)

## Two paths with different jobs

The management computer reaches the gateway over a private path such as OpenSSH over Tailscale. For guest administration, ProxyJump asks the host to open a TCP connection to the guest. The connection originates on the host. A guest initiating a new connection to the host encounters the input firewall instead. The host can allow return traffic for its own established connections without becoming a general Tailscale router.

Guest internet access uses a separate path. Consider an example DNS query to `1.1.1.1`.

| Where | What the node sees | Decision |
|---|---|---|
| Linux guest | Source `10.86.10.87`, destination `1.1.1.1` | Send via DHCP gateway `10.86.10.1` |
| Gateway | Input `GUEST_NIC`, source in the guest subnet | Policy 1001 chooses table 177. Forward to `10.86.20.2` through transit |
| Home LAN | Gateway LAN → relay LAN | WireGuard UDP 51822 |
| Relay | Decrypted guest packet arriving on `wg-transit` | Policy 1002 chooses table 177 and `wg-egress` |
| Home router | Relay → public VPS | WireGuard UDP 51821, ordinary home NAT on the outer flow |
| VPS | Guest source still present on `wg-egress` | SNAT on the public interface replaces the guest source |
| Resolver | Request from the public VPS IP | Reply to the VPS |

On the return path, connection tracking reverses SNAT. The VPS routes the guest subnet to the relay peer. The relay routes it through transit. The gateway delivers it to the guest interface. Both intermediate firewalls restrict replies to established or related flows.

## Why this routing design

- **Two separate WireGuard sessions.** The relay is the boundary between the local transport and the external tunnel. It sees the inner IP packet. Application TLS still matters. Two hops add latency and another failure dependency.
- **Table 177 on each router.** Matching both guest source and input device separates guest routing from the host's own SSH, updates and WireGuard endpoint traffic. These tables are local to each machine.
- **Explicit routes.** `Table = off` on the gateway and relay lets the boot units and tunnel hooks manage routes. `AllowedIPs = 0.0.0.0/0` on an outbound peer permits arbitrary public destinations through that peer. The firewall determines what may be forwarded. The VPS uses automatic routes for the relay and the guest subnet.
- **Source NAT at the VPS.** The guest address remains visible across the internal links. That made it possible to match the guest's DNS requests at the VPS in test 02.
- **Packet size.** The reference uses MTU 1380 on the WireGuard interfaces and advertises it through DHCP option 26. The relay caps IPv4 TCP MSS at 1340 on both directions when the offered value is larger. This allows 20 bytes each for base IPv4 and TCP headers. It does not repair every path MTU issue.
- **Boot ordering.** Each base unit disables forwarding, loads scoped firewall tables, installs the fallback and policy rule, then enables forwarding. The tunnel units depend on the base. On Proxmox the base also runs before guest startup. Ordering alone cannot guarantee successful execution of every dependency.
- **Other network services.** The stock `/etc/nftables.conf` flushes every table, and systemd-networkd deletes rules and routes it did not create. A drop-in for `nftables.service` loads the project table again after each start, reload or stop. A networkd setting keeps foreign rules and routes. The firewall and the routing fallback back each other up. With either one alone, guest traffic still does not leave through the home router.

## Failure model

| Condition | Expected outcome | Evidence |
|---|---|---|
| Both preferred routes exist and peers respond | Guest uses the VPS | Field checks 01, 02 and 06 |
| Relay egress interface removed | Table 177 returns unreachable on the relay | Field check 03 |
| Gateway transit interface removed | Table 177 returns unreachable on the gateway | Field check 04 |
| Tunnel still up, VPS unreachable | Traffic stalls until timeout | [Install lab](../tests/README.md#install-lab) |
| Base start fails after forwarding is disabled | Dependent tunnels should not start, inspect logs | Design expectation, untested |
| nftables or systemd-networkd restarts or reconfigures | Project table, rule and fallback remain | [Install lab](../tests/README.md#install-lab) |
| Someone flushes the ruleset by hand | Routing still avoids the home router, but guests can reach the gateway itself | [Operations](operations.md#after-firewall-or-network-changes) |

An unreachable route terminates the matching lookup. An empty table could allow the next policy rule to select the main route. The explicit fallback avoids that ambiguity. Never remove the catch-all firewall restrictions just to restore guest connectivity.

## Fidelity of the reference build

The topology, policy priorities, ports, fallback metrics and observed outcomes follow the original build. The reference uses its own example addresses. Other files were reconstructed from their observed behavior and configuration excerpts. Consistent tunnel MTUs, configurable subnets, the nftables and networkd drop-ins, blocking new relay-local egress input, installation helpers, key validation and CI are reference-build choices. No raw image, backup, inventory of unrelated services or complete host firewall dump is included.
