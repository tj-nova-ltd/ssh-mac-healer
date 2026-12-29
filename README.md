<p align="center"><img src="./assets/banner.png" alt="ssh-mac-healer banner" width="100%" /></p>

# ssh-mac-healer

> **Router rebooted and DHCP shuffled all your homelab IPs? Heal `~/.ssh/config` automatically by physical NIC MAC address in under 1 second.**

[![PyPI version](https://img.shields.io/pypi/v/ssh-mac-healer.svg)](https://pypi.org/project/ssh-mac-healer/)
[![CI](https://github.com/tj-nova-ltd/ssh-mac-healer/actions/workflows/ci.yml/badge.svg)](https://github.com/tj-nova-ltd/ssh-mac-healer/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-3776ab.svg)](https://pypi.org/project/ssh-mac-healer/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-0-10b981.svg)](#features)
[![License: MIT](https://img.shields.io/badge/License-MIT-0f766e.svg)](./LICENSE)

---

## Why This Exists

Every homelabber, Mac mini build-farm owner, or multi-machine developer knows the pain:
- Your ISP router reboots or refuses static DHCP reservations.
- Your headless Mac mini, Linux workstation, or NAS comes back on `.77` instead of `.42`.
- Every `ssh build-mini`, VS Code Remote-SSH session, and rsync job breaks until you hunt down the new IP.

**`ssh-mac-healer`** binds your `~/.ssh/config` host aliases to their **immutable physical NIC MAC addresses** (supporting both Ethernet + Wi-Fi MACs per machine), verifies TCP SSH port reachability before touching anything, backs up `~/.ssh/config.bak`, and surgically updates only the changed `HostName` line.

## Install

```bash
pip install ssh-mac-healer
```

Zero third-party dependencies — 100% Python standard library across **Windows, macOS, and Linux**.

## 30-Second Quickstart

```bash
# 1. Generate a starter MAC mapping file
ssh-mac-healer --init-example ~/.ssh/mac-hosts.json

# 2. Inspect your current local ARP table to grab your machines' MACs
ssh-mac-healer --dump-arp

# 3. Preview or heal ~/.ssh/config (optionally sweep your /24 subnet first)
ssh-mac-healer --sweep 192.168.1 --dry-run
ssh-mac-healer --sweep 192.168.1
```

### Example `~/.ssh/mac-hosts.json`

```json
{
  "hosts": [
    {
      "alias": "m4-build-mini",
      "macs": ["aa:bb:cc:11:22:33", "aa:bb:cc:11:22:34"],
      "port": 22
    },
    {
      "alias": "nas-box",
      "mac": "de:ad:be:ef:00:01",
      "port": 22
    }
  ]
}
```

## Features

- **Cross-Platform ARP Parser**: Handles Windows (`arp -a` hyphenated), macOS (`arp -an` stripped leading zeros like `a:b:c:...`), and Linux (`ip neigh` / `arp -an`).
- **Dual-NIC Ready**: List both wired Ethernet and Wi-Fi MACs for the same `Host`; whichever interface is online and passes TCP port verification wins.
- **Surgical & Safe**: Preserves inline comments, indentation, `Match` directives, and all other `Host` blocks. Always writes `~/.ssh/config.bak` before saving.
- **Fast `/24` ARP Warmup (`--sweep`)**: 64-thread non-blocking TCP connect sweep populates cold OS ARP tables in ~0.8s without requiring root/admin raw-socket `ping` privileges.

## Python API

```python
from pathlib import Path
from ssh_mac_healer import HostTarget, heal_targets

results = heal_targets(
    targets=[HostTarget(alias="build-mini", macs=["aa:bb:cc:11:22:33"], port=22)],
    ssh_config_path=Path.home() / ".ssh" / "config",
    subnet_prefix="192.168.1",
)
for r in results:
    print(r.alias, r.ip, r.updated, r.note)
```

## License

MIT License — Copyright (c) 2026 [TJ NOVA LTD](https://tjnovaltd.com). See [`LICENSE`](./LICENSE).
