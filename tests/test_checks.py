"""Reproduce the guest probe's failure modes without contacting public services."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts import inventory, stage


class GuestProbe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        self.command("ip", """
            [[ $* == '-6 route show default' ]] || exit 99
            echo "${ROUTE:-}"
            exit "${ROUTE_RC:-0}"
        """)
        self.command("curl", """
            [[ $1 == -q ]] || exit 99
            if [[ " $* " == *' -4 '* ]]; then
                echo "${V4:-198.51.100.46}"
                exit "${V4_RC:-0}"
            fi
            [[ " $* " == *' -6 '* ]] || exit 99
            exit "${V6_RC:-7}"
        """)
        self.command("getent", '[[ $2 != "${BAD_NAME:-}" ]]')

    def command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o700)

    def expect(self, code, **env):
        result = subprocess.run(
            ["/bin/bash", "scripts/guest-check.sh", "198.51.100.46"],
            cwd=stage.ROOT, env={"PATH": str(self.bin), **env},
            capture_output=True, text=True, timeout=5,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, code, output)
        self.assertTrue(output.startswith(("PASS", "FAIL", "INCONCLUSIVE")[code]), output)

    def test_baseline(self):
        self.expect(0)

    def test_ipv6_default_or_working_connection(self):
        self.expect(1, ROUTE="default via fe80::1 dev eth0")
        self.expect(1, V6_RC="0")

    def test_unexpected_ipv4(self):
        self.expect(1, V4="198.51.100.47")

    def test_broken_route_lookup_and_dns_cannot_pass(self):
        self.expect(2, ROUTE_RC="2", V6_RC="6")
        self.expect(2, ROUTE_RC="2")

    def test_inconclusive_curl_errors(self):
        for rc in ("6", "28", "35", "60"):
            with self.subTest(rc=rc):
                self.expect(2, V6_RC=rc)
        self.expect(2, V4_RC="7")
        self.expect(2, V4="not an address")
        self.expect(2, V4="999.0.0.1")

    def test_failure_of_either_name_lookup(self):
        for name in ("example.org", "example.net"):
            self.expect(2, BAD_NAME=name)


class Inventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.addCleanup(os.umask, os.umask(0o077))
        for role, files in inventory.REQUIRED.items():
            for rel in files:
                f = self.base / role / "etc" / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("fixture\n")
                f.chmod(0o600)

    def test_verified_install_list(self):
        for role, files in inventory.REQUIRED.items():
            output = subprocess.check_output(
                ["python3", "scripts/inventory.py", role, str(self.base / role), "--paths"],
                cwd=stage.ROOT, text=True,
            )
            self.assertEqual(output.splitlines(), ["etc/" + name for name in sorted(files)])

    def test_writable_staging_directories(self):
        root = self.base / "vps"
        for directory in (root, root / "etc", root / "etc/wireguard"):
            directory.chmod(0o770)
            with self.assertRaises(ValueError):
                inventory.check_directory("vps", root)
            directory.chmod(0o700)

    def test_every_required_path(self):
        for role, files in inventory.REQUIRED.items():
            root = self.base / role
            inventory.check_directory(role, root)
            for rel in sorted(files):
                with self.subTest(role=role, file=rel):
                    path = root / "etc" / rel
                    path.rename(self.base / "removed")
                    with self.assertRaisesRegex(ValueError, "missing"):
                        inventory.check_directory(role, root)
                    (self.base / "removed").rename(path)

    def test_missing_firewall_fails_before_native_parsers(self):
        root = self.base / "relay"
        (root / "etc/homelab/relay-firewall.nft").unlink()
        cmd = ["bash", "scripts/validate.sh", str(root), "relay"]
        result = subprocess.run(cmd, cwd=stage.ROOT, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("relay-firewall.nft", result.stderr)

    def test_wrong_role_and_extra_file(self):
        root = self.base / "vps"
        with self.assertRaises(ValueError):
            inventory.check_directory("gateway", root)
        (root / "etc/extra").write_text("extra")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            inventory.check_directory("vps", root)

    def test_scripts_explain_a_refusal(self):
        for script in ("install-new.sh", "validate.sh"):
            result = subprocess.run(["bash", "scripts/" + script], cwd=stage.ROOT,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Usage: bash scripts/" + script, result.stderr)

    def test_insecure_mode_empty_file_and_symlink(self):
        root = self.base / "vps"
        path = root / "etc/wireguard/wg-egress.conf"
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            inventory.check_directory("vps", root)
        path.chmod(0o600)
        path.write_text("")
        with self.assertRaises(ValueError):
            inventory.check_directory("vps", root)
        path.unlink()
        path.symlink_to(root / "etc/sysctl.d/90-homelab-egress.conf")
        with self.assertRaises(ValueError):
            inventory.check_directory("vps", root)
