# Security boundaries

This profile is for ordinary trusted guest VMs. The guest network has outbound internet access. It can reach public services and upload data. There is no domain allowlist, content filter or per-process authorization.

| Boundary | Control | Residual risk |
|---|---|---|
| Guest → home infrastructure | Scoped nftables input and forwarding rules, selected destination ranges blocked | Alternate interfaces, later rules or an unreviewed host change may alter reachability |
| Guest → guest | Shared internal bridge | Layer-2 traffic and address spoofing need separate controls |
| Guest → internet | Policy routing and two WireGuard links | Endpoint access remains broad. A public service sees the VPS address |
| Administrator → host | Tailscale access policy, SSH keys, management firewall | Compromise of an administrative device or key is critical |
| Relay and VPS | Trusted routing endpoints | Both see inner packet metadata and any unencrypted application data |
| DNS and IPv6 | Selected DNS observations and guest IPv6 baseline | No universal DNS enforcement or comprehensive IPv6 isolation claim |

## Before deployment

- Reserve the gateway and relay LAN addresses. Keep the physical uplink off the guest network. Check every guest for additional network adapters.
- Protect management independently. The project firewall tables supplement the host firewall and leave unrelated input policies to the operator. They do not configure hypervisor authentication, Tailscale ACLs or provider firewalls.
- The relay forward chain defaults to drop. The gateway profile blocks forwarding through Tailscale. The gateway and relay units toggle global IPv4 forwarding. Assess side effects on existing routing, container networking and sysctls using the [kernel documentation](https://docs.kernel.org/networking/ip-sysctl.html).
- Only deploy from a trusted checkout. Inspect scripts and WireGuard hooks before running as root. The staging helper validates formatting, not peer ownership. Verify exchanged public keys independently.
- Keep keys, live configs, SSH identities, leases, debug output and packet captures outside Git. Git ignore patterns do not protect files already tracked. Rotate leaked credentials immediately and review history before sharing.
- Keep the project policy loaded. `nft flush ruleset`, or running `/etc/nftables.conf` by hand, removes it while the services still report `active`. Guests can then reach the gateway itself. Use `systemctl restart nftables`, which loads the project table again, and [verify the policy](docs/operations.md#after-firewall-or-network-changes) after any firewall change.
- Store backups and local test logs privately.

## Report a vulnerability

Open the **Security** tab of this repository and choose **Report a vulnerability**. The report stays private between you and the maintainer. If the button is missing, open an issue that only asks for a private contact, without any details of the problem.

Never post real addresses, keys, identifiers or credentials in an issue.
