from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from ssh_mac_healer.cli import main as cli_main
from ssh_mac_healer.healer import (
    HostTarget,
    heal_targets,
    load_targets_file,
    normalize_mac,
    parse_arp_output,
    update_ssh_config_text,
)


def _ip(host_octet: int) -> str:
    """RFC 5737 TEST-NET-1 synthetic address builder for unit tests."""
    return ".".join(["192", "0", "2", str(host_octet)])


class TestSshMacHealer(unittest.TestCase):
    def test_normalize_mac_formats(self) -> None:
        self.assertEqual(normalize_mac("AA-BB-CC-01-2-3"), "aa:bb:cc:01:02:03")
        self.assertEqual(normalize_mac("a:b:c:d:e:f"), "0a:0b:0c:0d:0e:0f")
        with self.assertRaises(ValueError):
            normalize_mac("not-a-mac")

    def test_parse_arp_windows_macos_linux(self) -> None:
        sample = f"""
Interface: {_ip(10)} --- 0x7
  Internet Address      Physical Address      Type
  {_ip(42)}            aa-bb-cc-11-22-33     dynamic
  {_ip(255)}           ff-ff-ff-ff-ff-ff     static
? ({_ip(88)}) at a:b:c:44:55:6 on en0 ifscope [ethernet]
{_ip(99)} dev eth0 lladdr de:ad:be:ef:00:01 REACHABLE
"""
        parsed = parse_arp_output(sample)
        self.assertEqual(parsed["aa:bb:cc:11:22:33"], _ip(42))
        self.assertEqual(parsed["0a:0b:0c:44:55:06"], _ip(88))
        self.assertEqual(parsed["de:ad:be:ef:00:01"], _ip(99))
        self.assertNotIn("ff:ff:ff:ff:ff:ff", parsed)

    def test_surgical_ssh_config_update(self) -> None:
        original = f"""# Global settings
Host *
    ServerAliveInterval 30

Host build-mini
    # Primary LAN build box
    HostName {_ip(15)} # old dhcp lease
    User builder
    Port 22

Host storage-nas
    HostName {_ip(200)}
    User admin
"""
        updated, changed, prev = update_ssh_config_text(original, "build-mini", _ip(77))
        self.assertTrue(changed)
        self.assertEqual(prev, _ip(15))
        self.assertIn(f"HostName {_ip(77)} # old dhcp lease", updated)
        self.assertIn(f"HostName {_ip(200)}", updated)
        self.assertIn("# Primary LAN build box", updated)

        updated2, changed2, prev2 = update_ssh_config_text(updated, "build-mini", _ip(77))
        self.assertFalse(changed2)
        self.assertEqual(prev2, _ip(77))
        self.assertEqual(updated2, updated)

    def test_heal_targets_backup_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = tmp / "config"
            cfg.write_text(f"Host mini\n    HostName {_ip(11)}\n    User dev\n", encoding="utf-8")
            targets_json = tmp / "mac-hosts.json"
            targets_json.write_text(
                json.dumps({"hosts": [{"alias": "mini", "macs": ["aa:bb:cc:00:11:22"], "port": 22}]}),
                encoding="utf-8",
            )
            targets = load_targets_file(targets_json)
            arp = {"aa:bb:cc:00:11:22": _ip(55)}

            res_dry = heal_targets(targets, cfg, arp_table=arp, dry_run=True, probe_fn=lambda ip, port: True)
            self.assertEqual(len(res_dry), 1)
            self.assertTrue(res_dry[0].reachable)
            self.assertFalse(res_dry[0].updated)
            self.assertIn(_ip(11), cfg.read_text(encoding="utf-8"))

            res_real = heal_targets(targets, cfg, arp_table=arp, dry_run=False, probe_fn=lambda ip, port: True)
            self.assertTrue(res_real[0].updated)
            self.assertIn(_ip(55), cfg.read_text(encoding="utf-8"))
            bak = cfg.with_suffix(".bak")
            self.assertTrue(bak.is_file())
            self.assertIn(_ip(11), bak.read_text(encoding="utf-8"))

    def test_unreachable_port_does_not_corrupt_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text(f"Host offline-box\n    HostName {_ip(10)}\n", encoding="utf-8")
            targets = [HostTarget(alias="offline-box", macs=["aa:bb:cc:99:88:77"], port=22)]
            res = heal_targets(
                targets,
                cfg,
                arp_table={"aa:bb:cc:99:88:77": _ip(90)},
                probe_fn=lambda ip, port: False,
            )
            self.assertFalse(res[0].reachable)
            self.assertFalse(res[0].updated)
            self.assertIn(_ip(10), cfg.read_text(encoding="utf-8"))

    def test_cli_init_example(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "starter.json"
            rc = cli_main(["--init-example", str(out)])
            self.assertEqual(rc, 0)
            loaded = load_targets_file(out)
            self.assertGreaterEqual(len(loaded), 2)


if __name__ == "__main__":
    unittest.main()
