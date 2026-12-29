"""Command-line entrypoint for ssh-mac-healer."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .healer import heal_targets, load_targets_file, read_system_arp_table

EXAMPLE_CONFIG = {
    "hosts": [
        {
            "alias": "homelab-mini",
            "macs": ["aa:bb:cc:11:22:33", "aa:bb:cc:11:22:34"],
            "port": 22,
        },
        {
            "alias": "nas-box",
            "mac": "de:ad:be:ef:00:01",
            "port": 22,
        },
    ]
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ssh-mac-healer",
        description="Auto-heal ~/.ssh/config HostName entries by physical NIC MAC address after LAN DHCP IP changes.",
    )
    p.add_argument(
        "-t",
        "--targets",
        type=Path,
        default=Path.home() / ".ssh" / "mac-hosts.json",
        help="Path to JSON target mapping file (default: ~/.ssh/mac-hosts.json)",
    )
    p.add_argument(
        "-c",
        "--ssh-config",
        type=Path,
        default=Path.home() / ".ssh" / "config",
        help="Path to OpenSSH client config file (default: ~/.ssh/config)",
    )
    p.add_argument(
        "--sweep",
        default="",
        metavar="PREFIX",
        help="Optional /24 prefix (e.g. 192.168.1) to TCP-probe when a target MAC is missing from ARP cache",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Report changes without modifying ~/.ssh/config",
    )
    p.add_argument(
        "--dump-arp",
        action="store_true",
        help="Print normalized local ARP/neighbor table and exit",
    )
    p.add_argument(
        "--init-example",
        type=Path,
        metavar="OUT_JSON",
        help="Write an example mac-hosts.json file and exit",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON summary",
    )
    p.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.init_example:
        args.init_example.parent.mkdir(parents=True, exist_ok=True)
        args.init_example.write_text(json.dumps(EXAMPLE_CONFIG, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote example target mapping to {args.init_example}")
        return 0

    if args.dump_arp:
        arp = read_system_arp_table()
        if args.json:
            print(json.dumps(arp, indent=2, sort_keys=True))
        else:
            for mac, ip in sorted(arp.items(), key=lambda kv: kv[1]):
                print(f"{mac}  ->  {ip}")
        return 0

    if not args.targets.is_file():
        print(
            f"Target mapping file not found: {args.targets}\n"
            f"Run `ssh-mac-healer --init-example {args.targets}` to create a starter template.",
            file=sys.stderr,
        )
        return 2

    targets = load_targets_file(args.targets)
    results = heal_targets(
        targets=targets,
        ssh_config_path=args.ssh_config,
        subnet_prefix=args.sweep.strip(),
        dry_run=args.dry_run,
    )

    if args.json:
        print(json.dumps([r.to_dict() for r in results], indent=2))
    else:
        for r in results:
            badge = "HEALED" if r.updated else ("OK    " if r.reachable else "MISS  ")
            loc = f"{r.ip}:{r.port}" if r.ip else "-"
            print(f"[{badge}] {r.alias:<18} {loc:<20} {r.note}")

    return 0 if all(r.reachable for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
