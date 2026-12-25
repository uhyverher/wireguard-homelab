"""Offline checks with ephemeral, syntactically valid key material."""
import base64
import json
import os
from pathlib import Path
import re
import tempfile
import unittest

from scripts import check_gateway, stage

PRIVATE_ADDRESS = re.compile(
    r"\b(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+(?:/\d+)?")


class TestRender(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.site = json.loads((stage.ROOT / "configs/site.json.example").read_text())
        self.site["VPS_IP"] = "1.1.1.1"  # syntax fixture only, no packets
        for name in stage.KEYS.values():
            path = self.work / name
            path.write_bytes(base64.b64encode(os.urandom(32)))
            path.chmod(0o600)

    def build(self, role):
        out = self.work / role
        files = stage.stage(role, self.site, self.work, out)
        return {name: out / "etc" / name for name in files}

    def reject(self, message="", **changes):
        with self.assertRaisesRegex(ValueError, message):
            stage.validate_site({**self.site, **changes})

    def test_inventory_and_substitution(self):
        for role, count in zip(stage.ROLES, (9, 9, 2)):
            files = self.build(role)
            self.assertEqual(len(files), count)
            for name, file in files.items():
                self.assertNotRegex(file.read_text(), stage.TOKEN)
                if name.startswith("wireguard/"):
                    self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(file.read_text().count("PrivateKey = "), 1)
                else:
                    self.assertNotIn("PrivateKey", file.read_text())

    def test_every_template_is_listed(self):
        for role, files in stage.TEMPLATES.items():
            found = {p.name for p in (stage.ROOT / "configs" / role).glob("*.in")}
            self.assertEqual(found, set(files))

    def test_role_key_mapping(self):
        for role, tunnel, peer in [
            ("gateway", "transit", "relay-transit.pub"), ("relay", "transit", "gateway-transit.pub"),
            ("relay", "egress", "vps-egress.pub"), ("vps", "egress", "relay-egress.pub")
        ]:
            cfg = stage.render(role, self.site, self.work)[f"wireguard/wg-{tunnel}.conf"]
            self.assertIn("PublicKey = " + (self.work / peer).read_text(), cfg)
            self.assertIn("PrivateKey = " + (self.work / (tunnel + ".key")).read_text(), cfg)

    def test_no_project_address_is_hard_coded(self):
        # Only the blocked destination ranges may appear literally in a template.
        for role, files in stage.TEMPLATES.items():
            for name in files:
                text = (stage.ROOT / "configs" / role / name).read_text()
                self.assertLessEqual(set(PRIVATE_ADDRESS.findall(text)),
                                     {str(block) for block in stage.PRIVATE}, name)

    def test_custom_subnets(self):
        self.site.update(GUEST_NET="192.168.231.0/24", TRANSIT_NET="172.20.5.8/30",
                         EGRESS_NET="10.9.8.4/30")
        gateway, relay, vps = map(self.build, stage.ROLES)
        self.assertIn("dhcp-range=192.168.231.40,192.168.231.180,", gateway["homelab/dhcp.conf"].read_text())
        self.assertIn("dhcp-option=3,192.168.231.1\n", gateway["homelab/dhcp.conf"].read_text())
        self.assertIn("Address = 172.20.5.9/30", gateway["wireguard/wg-transit.conf"].read_text())
        self.assertIn("via 172.20.5.10 ", gateway["wireguard/wg-transit.conf"].read_text())
        self.assertIn("Address = 172.20.5.10/30", relay["wireguard/wg-transit.conf"].read_text())
        self.assertIn("Address = 10.9.8.6/32", relay["wireguard/wg-egress.conf"].read_text())
        self.assertIn("Address = 10.9.8.5/30", vps["wireguard/wg-egress.conf"].read_text())
        self.assertIn("AllowedIPs = 10.9.8.6/32, 192.168.231.0/24", vps["wireguard/wg-egress.conf"].read_text())

    def test_invalid_subnets(self):
        self.reject("host bits", GUEST_NET="10.86.10.1/24")
        self.reject("private /24", GUEST_NET="10.86.0.0/16")
        self.reject("private /30", TRANSIT_NET="10.86.20.0/24")
        self.reject("private /24", GUEST_NET="8.8.8.0/24")
        self.reject("Invalid GUEST_NET", GUEST_NET="guests")

    def test_overlapping_networks(self):
        self.reject("overlaps", TRANSIT_NET="10.86.10.4/30")
        self.reject("overlaps", EGRESS_NET=self.site["TRANSIT_NET"])
        self.reject("overlaps", GUEST_NET="172.22.64.0/24")
        # Hosts outside the transit /30 must still not share its enclosing /24.
        self.reject("overlaps", GATEWAY_LAN="10.86.20.36", RELAY_LAN="10.86.20.84")

    def test_lan(self):
        for prefix in ("10.0.1", "172.16.1", "192.168.1"):
            stage.validate_site({**self.site, "GATEWAY_LAN": prefix + ".36", "RELAY_LAN": prefix + ".84"})
        for prefix in ("172.32.64", "100.85.19"):
            self.reject("private /24", GATEWAY_LAN=prefix + ".36", RELAY_LAN=prefix + ".84")
        self.reject("two distinct hosts", RELAY_LAN=self.site["GATEWAY_LAN"])
        self.reject("two distinct hosts", RELAY_LAN="172.22.65.84")
        self.reject("two distinct hosts", RELAY_LAN="172.22.64.255")

    def test_interface_names(self):
        for field in stage.NICS:
            for nic in ("lo", "wg-transit", "wg-egress", "tailscale0", "bad nic", "ens19;", "wlan0\n", "*", "x"*16):
                with self.subTest(field=field, nic=nic):
                    self.reject(field, **{field: nic})

    def test_fields_and_public_address(self):
        for field in self.site:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "complete set"):
                stage.validate_site({k: v for k, v in self.site.items() if k != field})
        self.reject("complete set", EXTRA="value")
        self.reject("strings", WAN=3)
        for address in ("198.51.100.46", "10.0.0.1", "224.0.0.1"):
            self.reject("public IPv4", VPS_IP=address)

    def test_guest_nic_reaches_every_rule(self):
        self.site.update(GUEST_NIC="ens19", RELAY_NIC="enp1s0")
        gateway, relay = self.build("gateway"), self.build("relay")
        self.assertIn("interface=ens19", gateway["homelab/dhcp.conf"].read_text())
        self.assertIn("iif ens19 lookup", gateway["systemd/system/homelab-gateway.service"].read_text())
        firewall = gateway["homelab/gateway-firewall.nft"].read_text()
        self.assertIn('iifname "ens19"', firewall)
        self.assertIn('oifname "ens19"', firewall)
        self.assertNotIn("vmbr1", firewall)
        self.assertIn('iifname "enp1s0"', relay["homelab/relay-firewall.nft"].read_text())

    def test_gateway_preflight(self):
        self.site["GUEST_NIC"] = "ens19"
        conf = self.build("gateway")["homelab/dhcp.conf"].read_text()
        self.assertEqual(check_gateway.staged_dhcp(conf), ("ens19", "10.86.10.1"))
        with self.assertRaises(ValueError):
            check_gateway.staged_dhcp("interface=ens19\n")
        address = {"family": "inet", "local": "10.86.10.1", "prefixlen": 24}
        nic = {"ifname": "ens19", "flags": ["UP"], "addr_info": [address]}
        check_gateway.check("ens19", "10.86.10.1", [nic], [{"dev": "ens18"}])
        for device, routes in ((nic, [{"dev": "ens19"}]),
                               (nic, [{"nexthops": [{"dev": "ens19"}]}]),
                               ({**nic, "flags": []}, []),
                               ({**nic, "addr_info": []}, []),
                               ({**nic, "addr_info": [{**address, "local": "10.86.10.2"}]}, []),
                               ({**nic, "ifname": "ens18"}, [])):
            with self.subTest(device=device, routes=routes), self.assertRaises(ValueError):
                check_gateway.check("ens19", "10.86.10.1", [device], routes)

    def test_no_overwrite(self):
        self.build("vps")
        with self.assertRaises(FileExistsError):
            self.build("vps")

    def test_key_handling(self):
        key = self.work / "egress.key"
        key.chmod(0o644)
        with self.assertRaises(ValueError):
            self.build("vps")
        key.chmod(0o600)
        key.write_text("invalid")
        with self.assertRaises(ValueError):
            self.build("vps")
        self.assertFalse((self.work / "vps").exists())

    def test_fail_closed_order(self):
        for role, pref, tunnel in (("gateway", 1001, "transit"), ("relay", 1002, "egress")):
            files = self.build(role)
            unit = files[f"systemd/system/homelab-{role}.service"].read_text()
            parts = ["ip_forward=0", "nft -f", "unreachable default metric 32767 table 177",
                     f"rule add pref {pref}", "ip_forward=1"]
            indices = [unit.index(p) for p in parts]
            self.assertEqual(indices, sorted(indices))
            wg = files[f"wireguard/wg-{tunnel}.conf"].read_text()
            self.assertIn("metric 100 table 177", wg)
            self.assertIn("Table = off", wg)
            rules = files[f"homelab/{role}-firewall.nft"].read_text()
            self.assertNotIn("flush ruleset", rules)
            self.assertIn("ct state established,related", rules)

    def test_policy_survives_other_network_services(self):
        for role in ("gateway", "relay"):
            files = self.build(role)
            nftables = files["systemd/system/nftables.service.d/10-homelab.conf"].read_text()
            for hook in ("ExecStartPost", "ExecReload", "ExecStopPost"):
                self.assertIn(f"{hook}=-/usr/sbin/nft -f /etc/homelab/{role}-firewall.nft", nftables)
            networkd = files["systemd/networkd.conf.d/10-homelab.conf"].read_text()
            self.assertIn("ManageForeignRoutes=no", networkd)
            self.assertIn("ManageForeignRoutingPolicyRules=no", networkd)


class TestDocumentation(unittest.TestCase):
    def test_relative_links_and_anchors(self):
        def anchors(path):
            text = re.sub(r"```.*?```", "", path.read_text(), flags=re.S)
            titles = [re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", t) for t in re.findall(r"^#+ (.+)$", text, re.M)]
            return {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titles}

        for file in stage.ROOT.rglob("*.md"):
            for ref in re.findall(r"\]\(([^)]+)\)", file.read_text()):
                if ref.startswith("https://"):
                    continue
                name, _, anchor = ref.partition("#")
                target = file.parent / name if name else file
                with self.subTest(file=file.name, ref=ref):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))


if __name__ == "__main__":
    unittest.main()
