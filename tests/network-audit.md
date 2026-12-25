# Field audit · Linux guest

[Overview](../README.md) · [Recovery](../docs/operations.md)

**Seven checks passed on the original homelab.** Report reconstructed from operator-provided terminal output. Addresses and identifiers have been substituted. The commands below are a repeatable procedure for the same checks. No raw packet captures, private endpoints or keys are included. The new templates have a separate [offline suite](test_stage.py).

**Before testing** — Start with a working connection. Use a disposable guest, a maintenance window, independent host consoles and an operator on standby. Tests 03, 04 and 07 interrupt connectivity for all guests on this path. Recover and reconfirm the baseline after each interruption. Do not rely on an SSH session through the tunnel under test. Stop if the positive control fails.

The original gateway ran on Proxmox and the relay on a Raspberry Pi. The commands use the current file and service names. For captures, replace `vmbr0` with the **LAN uplink** of your gateway and `wlan0` with your `RELAY_NIC`. Skip service-specific checks for components you do not run, such as TCP 8006 or `tailscaled.service`. Record skipped checks separately.

Map the example addresses to your site before running any commands. Check the guest lease, LAN endpoints, tunnel addresses and interface names. Run host commands as root. Capture only traffic on infrastructure you control. The tests contact ipify, Cloudflare and the example domains.

## 01 Egress

**PASS** · The guest received the VPS public IPv4. There was no default IPv6 route and the forced IPv6 request failed. The resolver file listed `1.1.1.1` and `1.0.0.1`.

```bash
# Guest
curl -4 --noproxy '*' --max-time 5 https://api.ipify.org
echo
ip -6 route show default
curl -6 --noproxy '*' --max-time 5 https://api64.ipify.org
cat /etc/resolv.conf
```

Compare IPv4 with the provider console. A failed IPv6 request alone does not demonstrate a permanent IPv6 policy.

## 02 DNS

**PASS** · The VPS saw two A requests for `example.org` and `example.net` from the guest, plus two replies. The filter on the relay's Wi-Fi recorded zero matching packets and zero kernel drops.

Start both captures, wait until each is listening, then perform the guest lookups.

```bash
# Relay
timeout 60 tcpdump -ni wlan0 'port 53 and (host 1.1.1.1 or host 1.0.0.1)'
```

```bash
# VPS
timeout 60 tcpdump -ni wg-egress -c 4 'host 10.86.10.87 and port 53'
```

```bash
# Guest
getent ahostsv4 example.org
getent ahostsv4 example.net
```

Match names, requests and replies. A silent capture on both sides is inconclusive, for example after a cache hit. The result covers these conventional DNS lookups during the capture window. Browser-specific resolvers and encrypted DNS were outside scope.

## 03 Egress down

**PASS** · Stopping egress left the unreachable default on the relay. The guest saw a host-unreachable response from `10.86.20.2`. HTTPS failed.

First confirm both probes below work while connected. Then stop egress on the relay.

```bash
# Relay
systemctl stop wg-quick@wg-egress.service
ip -4 route show table 177
```

```bash
# Guest — repeat during each outage
ping -c 3 -W 2 1.1.1.1
curl -4 --noproxy '*' --max-time 5 https://1.1.1.1/cdn-cgi/trace
```

Restore even if a probe behaved unexpectedly. Do not publish the trace output, which can include network identifiers.

```bash
# Relay
systemctl start wg-quick@wg-egress.service
ip -4 route show table 177
```

Confirm the preferred route returned and repeat 01. If a probe succeeds during the outage, disconnect the test guest and investigate before continuing.

## 04 Transit down

**PASS** · The gateway's table retained the unreachable default. The guest received a response from `10.86.10.1` indicating the destination was unreachable. HTTPS timed out.

```bash
# Gateway
systemctl stop wg-quick@wg-transit.service
ip -4 route show table 177
```

Run the two guest probes from 03. Restore transit immediately afterwards.

```bash
# Gateway
systemctl start wg-quick@wg-transit.service
ip -4 route show table 177
```

Repeat 01 to confirm recovery. Both outage tests removed an interface. They did not simulate a silent remote peer with the interface still up.

## 05 Infrastructure

**PASS** · All five specified connections returned `NO_CONNECTION`. These were single TCP connection attempts from the guest to owned infrastructure. Adapt the example LAN addresses before testing.

| Destination | TCP port | Observed |
|---|---:|---|
| Gateway, guest address | 22 | NO_CONNECTION |
| Gateway, guest address | 8006 | NO_CONNECTION |
| Gateway, LAN address | 8006 | NO_CONNECTION |
| Relay, LAN address | 22 | NO_CONNECTION |
| Home router | 80 | NO_CONNECTION |

```bash
# Guest, Bash
for target in 10.86.10.1:22 10.86.10.1:8006 172.22.64.36:8006 172.22.64.84:22 172.22.64.254:80; do
  printf '%s ' "$target"
  timeout 3 bash -c 'true < /dev/tcp/"$1"/"$2"' _ "${target%:*}" "${target##*:}" \
    && echo OPEN || echo NO_CONNECTION
done
```

For stronger attribution, verify each service from an authorized management device first and compare firewall counters before and after the probes. A closed service can also produce this result. This check says nothing about guest-to-guest isolation.

## 06 Transport

**PASS** · Ten requests, ten replies, zero loss. Minimum / mean / maximum / deviation in milliseconds were `30.737 / 33.707 / 35.746 / 1.386`. The gateway capture counted 26 matching packets and zero kernel drops. The matched traffic showed UDP 51822 on the LAN. The relay capture showed corresponding flows on 51822 and 51821. Neither displayed direct ICMP to the test address.

```bash
# Gateway, first terminal
timeout 60 tcpdump -ni vmbr0 'udp port 51822 or host 1.1.1.1'
```

```bash
# Relay, second terminal
timeout 60 tcpdump -ni wlan0 'udp port 51822 or udp port 51821 or host 1.1.1.1'
```

```bash
# Guest, after both listeners start
ping -c 10 1.1.1.1
```

Wait for the capture windows to close. Compare the packet sequences and timestamps. Totals vary with handshakes, keepalives and other traffic. A timeout exit status of 124 is expected when `timeout` ends an otherwise running capture. Evidence applies only to the interfaces, filters and period observed.

## 07 Restarts

**PASS** · After sequential restarts, the VPS egress service, IPv4 forwarding and SNAT were present. The relay's three services, three project tables and routing policy returned. The gateway reported the base, transit, DHCP and Tailscale services active. The guest recovered a lease and returned the VPS IPv4.

Use each system's normal console restart controls, one node at a time. Wait for healthy service and guest egress before proceeding. Account for all other running workloads before restarting the hypervisor.

```bash
# VPS
systemctl is-active wg-quick@wg-egress.service
sysctl net.ipv4.ip_forward
iptables -t nat -S POSTROUTING
```

```bash
# Relay
systemctl is-active homelab-relay.service wg-quick@wg-transit.service wg-quick@wg-egress.service
ip -4 route show table 177
nft list tables
```

```bash
# Gateway
systemctl is-active homelab-gateway.service wg-quick@wg-transit.service homelab-dhcp.service tailscaled.service
ip -4 route show table 177
nft list tables
```

```bash
# Guest
ip -br -4 address
curl -4 --noproxy '*' --max-time 10 https://api.ipify.org
echo
```

This confirms the observed post-boot state. It does not measure every packet during startup or test simultaneous power loss.

## Recording a new run

Keep the original report unchanged. Create a separate dated entry with the tested Git revision, host versions, test ID, expected behavior, measured result, recovery confirmation and verdict. Use **INCONCLUSIVE** when a required positive control or observation is missing. Remove identifying addresses and sensitive output before sharing.
