# File map

[README](../README.md) · [Installation](install.md)

**Manual** files are examples. Merge selected values locally. Files ending in `.in` are templates. [stage.py](../scripts/stage.py) fills in the values from your `site.json` and your keys. All generated paths below sit inside a new private staging directory until the operator chooses to install.

## Shared inputs and management computer

| Source | Destination | Role |
|---|---|---|
| [site.json.example](../configs/site.json.example) | `/root/homelab/site.json` on each Linux node | Manual · addresses, interfaces and project subnets |
| [ssh_config.example](../configs/ssh_config.example) | [Client configuration](platforms.md#management-computer) | Manual · host and guest aliases |

## Gateway

| Source | Destination | Role |
|---|---|---|
| [proxmox-interfaces.example](../configs/gateway/proxmox-interfaces.example) | Proxmox network UI or reviewed interfaces excerpt | Manual · LAN and guest bridges |
| [gateway-firewall.nft.in](../configs/gateway/gateway-firewall.nft.in) | `/etc/homelab/gateway-firewall.nft` | Template · host and routing filters |
| [dhcp.conf.in](../configs/gateway/dhcp.conf.in) | `/etc/homelab/dhcp.conf` | Template · lease range and DHCP options |
| [wg-transit.conf.in](../configs/gateway/wg-transit.conf.in) | `/etc/wireguard/wg-transit.conf` | Template · preferred transit route |
| [90-homelab.conf.in](../configs/gateway/90-homelab.conf.in) | `/etc/sysctl.d/90-homelab.conf` | Template · forwarding off at boot |
| [base-dependency.conf.in](../configs/gateway/base-dependency.conf.in) | `/etc/systemd/system/wg-quick@wg-transit.service.d/10-homelab.conf` | Template · base dependency |
| [homelab-gateway.service.in](../configs/gateway/homelab-gateway.service.in) | `/etc/systemd/system/homelab-gateway.service` | Service · firewall, fallback and policy 1001 |
| [homelab-dhcp.service.in](../configs/gateway/homelab-dhcp.service.in) | `/etc/systemd/system/homelab-dhcp.service` | Service · DHCP only |
| [nftables.conf.in](../configs/gateway/nftables.conf.in) | `/etc/systemd/system/nftables.service.d/10-homelab.conf` | Template · load the project table again after nftables.service |
| [networkd.conf.in](../configs/gateway/networkd.conf.in) | `/etc/systemd/networkd.conf.d/10-homelab.conf` | Template · systemd-networkd keeps foreign rules and routes |

## Relay

| Source | Destination | Role |
|---|---|---|
| [relay-firewall.nft.in](../configs/relay/relay-firewall.nft.in) | `/etc/homelab/relay-firewall.nft` | Template · forwarding, MSS and input |
| [wg-transit.conf.in](../configs/relay/wg-transit.conf.in) | `/etc/wireguard/wg-transit.conf` | Template · LAN listener and guest return route |
| [wg-egress.conf.in](../configs/relay/wg-egress.conf.in) | `/etc/wireguard/wg-egress.conf` | Template · preferred exit route |
| [90-homelab.conf.in](../configs/relay/90-homelab.conf.in) | `/etc/sysctl.d/90-homelab.conf` | Template · forwarding off at boot |
| [base-dependency.conf.in](../configs/relay/base-dependency.conf.in) | `/etc/systemd/system/wg-quick@wg-transit.service.d/10-homelab.conf` and `/etc/systemd/system/wg-quick@wg-egress.service.d/10-homelab.conf` | Template · both tunnels depend on the base |
| [homelab-relay.service.in](../configs/relay/homelab-relay.service.in) | `/etc/systemd/system/homelab-relay.service` | Service · firewall, fallback and policy 1002 |
| [nftables.conf.in](../configs/relay/nftables.conf.in) | `/etc/systemd/system/nftables.service.d/10-homelab.conf` | Template · load the project table again after nftables.service |
| [networkd.conf.in](../configs/relay/networkd.conf.in) | `/etc/systemd/networkd.conf.d/10-homelab.conf` | Template · systemd-networkd keeps foreign rules and routes |

## VPS

| Source | Destination | Role |
|---|---|---|
| [wg-egress.conf.in](../configs/vps/wg-egress.conf.in) | `/etc/wireguard/wg-egress.conf` | Template · egress listener, route and SNAT |
| [90-homelab-egress.conf.in](../configs/vps/90-homelab-egress.conf.in) | `/etc/sysctl.d/90-homelab-egress.conf` | Template · enable IPv4 forwarding |
| [Firewall steps](install.md#5-activate-in-order) | UFW and provider firewall | Manual · preserve existing administrative access |

## Scripts and checks

| File | Run from | Behavior |
|---|---|---|
| [stage.py](../scripts/stage.py) | Each Linux node | Creates a new private directory with 9 gateway, 9 relay or 2 VPS files |
| [inventory.py](../scripts/inventory.py) | Generator and validator | Enforces exact per-role file sets and checks staged permissions |
| [validate.sh](../scripts/validate.sh) | Target Linux node | Parses staged files using native tools without activation |
| [check_gateway.py](../scripts/check_gateway.py) | Gateway installer | Checks DHCP interface address, state and default routes |
| [install-new.sh](../scripts/install-new.sh) | Fresh Linux node, root | Copies reviewed files and refuses existing targets |
| [guest-check.sh](../scripts/guest-check.sh) | Guest | Compares public IPv4, checks IPv6 baseline and DNS |
| [test_stage.py](../tests/test_stage.py) | Repository root | Offline checks with temporary key material |
| [test_checks.py](../tests/test_checks.py) | Repository root | Guest outcomes with simulated commands and incomplete inventories |
| [network_smoke.py](../tests/network_smoke.py) | Disposable Linux runner | Two live WireGuard links, SNAT and outage recovery in isolated namespaces |
| [check-native.sh](../tests/check-native.sh) | Disposable Linux runner | Invokes native parsers on temporary fixtures |
| [check.yml](../.github/workflows/check.yml) | GitHub Actions | Runs regression tests, native parsers and isolated packet tests |

No script changes the management computer, bridge configuration, provider firewall or tailnet. Never commit the staging output.
