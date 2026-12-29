"""Core ARP discovery, TCP port probing, and atomic ~/.ssh/config updater."""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import socket
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class HostTarget:
    alias: str
    macs: list[str]
    port: int = 22


@dataclass
class HealResult:
    alias: str
    matched_mac: str
    ip: str
    port: int
    reachable: bool
    updated: bool
    previous_ip: str
    note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_mac(mac: str) -> str:
    """Normalize any MAC representation (AA:BB:CC:DD:EE:FF, aa-bb-..., missing leading 0s) to lower colon form."""
    parts = re.split(r"[:\-]", mac.strip().lower())
    if len(parts) != 6 or not all(re.fullmatch(r"[0-9a-f]{1,2}", p) for p in parts):
        raise ValueError(f"Invalid MAC address: {mac!r}")
    return ":".join(p.zfill(2) for p in parts)


def parse_arp_output(raw_output: str) -> dict[str, str]:
    """Parse ARP / neighbor table output across Windows (`arp -a`), macOS (`arp -an`), and Linux (`ip neigh` / `arp -an`)."""
    mapping: dict[str, str] = {}
    ip_re = r"(\d{1,3}(?:\.\d{1,3}){3})"
    mac_re = r"([0-9a-fA-F]{1,2}(?:[:\-][0-9a-fA-F]{1,2}){5})"
    for line in raw_output.splitlines():
        ip_m = re.search(ip_re, line)
        mac_m = re.search(mac_re, line)
        if not ip_m or not mac_m:
            continue
        try:
            norm = normalize_mac(mac_m.group(1))
        except ValueError:
            continue
        if norm in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00"):
            continue
        mapping[norm] = ip_m.group(1)
    return mapping


def probe_tcp(ip: str, port: int = 22, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def sweep_subnet(prefix: str, port: int = 22, timeout: float = 0.25, workers: int = 64) -> None:
    """Touch each host in a /24 prefix (e.g. '192.0.2') so the OS populates its local ARP cache."""
    ips = [f"{prefix}.{i}" for i in range(1, 255)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lambda ip: probe_tcp(ip, port=port, timeout=timeout), ips))


def read_system_arp_table() -> dict[str, str]:
    merged: dict[str, str] = {}
    cmds: list[list[str]] = []
    if os.name == "nt":
        cmds.append(["arp", "-a"])
    else:
        if shutil.which("ip"):
            cmds.append(["ip", "neigh"])
        if shutil.which("arp"):
            cmds.append(["arp", "-an"])

    for cmd in cmds:
        try:
            cp = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=CREATE_NO_WINDOW,
                timeout=8,
            )
            merged.update(parse_arp_output(cp.stdout))
        except Exception:
            continue
    return merged


def update_ssh_config_text(config_text: str, host_alias: str, new_ip: str) -> tuple[str, bool, str]:
    """Update HostName inside the specific `Host <alias>` block without touching comments or other hosts."""
    lines = config_text.splitlines(keepends=True)
    in_target_block = False
    previous_ip = ""
    changed = False

    host_hdr_re = re.compile(r"^\s*Host\s+(.+?)\s*(?:#.*)?$", re.I)
    match_hdr_re = re.compile(r"^\s*Match\s+", re.I)
    hostname_re = re.compile(r"^(\s*HostName\s+)(\S+)(\s*(?:#.*)?\r?\n?)$", re.I)

    out_lines: list[str] = []
    for line in lines:
        m_host = host_hdr_re.match(line.rstrip("\r\n"))
        if m_host:
            tokens = m_host.group(1).split()
            in_target_block = host_alias in tokens
            out_lines.append(line)
            continue
        if match_hdr_re.match(line):
            in_target_block = False
            out_lines.append(line)
            continue

        if in_target_block:
            m_hn = hostname_re.match(line)
            if m_hn:
                previous_ip = m_hn.group(2)
                if previous_ip != new_ip:
                    line = f"{m_hn.group(1)}{new_ip}{m_hn.group(3)}"
                    changed = True
                in_target_block = False  # updated first HostName in block
        out_lines.append(line)

    return "".join(out_lines), changed, previous_ip


def load_targets_file(path: Path) -> list[HostTarget]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("hosts", raw) if isinstance(raw, dict) else raw
    targets: list[HostTarget] = []
    if isinstance(items, dict):
        for alias, spec in items.items():
            macs = [normalize_mac(m) for m in (spec.get("macs") or [spec["mac"]])]
            targets.append(HostTarget(alias=alias, macs=macs, port=int(spec.get("port", 22))))
    elif isinstance(items, list):
        for entry in items:
            macs = [normalize_mac(m) for m in (entry.get("macs") or [entry["mac"]])]
            targets.append(HostTarget(alias=str(entry["alias"]), macs=macs, port=int(entry.get("port", 22))))
    return targets


def heal_targets(
    targets: list[HostTarget],
    ssh_config_path: Path,
    arp_table: dict[str, str] | None = None,
    subnet_prefix: str = "",
    dry_run: bool = False,
    probe_fn=probe_tcp,
) -> list[HealResult]:
    arp = dict(arp_table) if arp_table is not None else read_system_arp_table()
    missing = any(not any(normalize_mac(m) in arp for m in t.macs) for t in targets)
    if (missing and subnet_prefix) and arp_table is None:
        sweep_subnet(subnet_prefix)
        arp = read_system_arp_table()

    cfg_exists = ssh_config_path.is_file()
    cfg_text = ssh_config_path.read_text(encoding="utf-8", errors="replace") if cfg_exists else ""
    any_file_change = False
    results: list[HealResult] = []

    for t in targets:
        norm_macs = [normalize_mac(m) for m in t.macs]
        matched_mac = ""
        found_ip = ""
        is_up = False
        for nm in norm_macs:
            cand_ip = arp.get(nm, "")
            if cand_ip:
                matched_mac = nm
                found_ip = cand_ip
                if probe_fn(cand_ip, t.port):
                    is_up = True
                    break

        if not found_ip:
            results.append(HealResult(t.alias, "", "", t.port, False, False, "", "MAC not present in ARP cache"))
            continue

        if not is_up:
            results.append(HealResult(t.alias, matched_mac, found_ip, t.port, False, False, "", f"Found IP {found_ip} in ARP, but TCP port {t.port} is unreachable"))
            continue

        if not cfg_exists:
            results.append(HealResult(t.alias, matched_mac, found_ip, t.port, True, False, "", f"SSH config {ssh_config_path} does not exist"))
            continue

        new_cfg, changed, prev_ip = update_ssh_config_text(cfg_text, t.alias, found_ip)
        if changed:
            cfg_text = new_cfg
            any_file_change = True
            note = "Would update HostName (dry-run)" if dry_run else f"Updated HostName {prev_ip} -> {found_ip}"
        elif prev_ip:
            note = "HostName already up to date"
        else:
            note = f"Host block '{t.alias}' or HostName directive not found in config"

        results.append(HealResult(t.alias, matched_mac, found_ip, t.port, True, changed and not dry_run, prev_ip, note))

    if any_file_change and not dry_run and cfg_exists:
        bak = ssh_config_path.with_suffix(ssh_config_path.suffix + ".bak")
        shutil.copy2(ssh_config_path, bak)
        ssh_config_path.write_text(cfg_text, encoding="utf-8")

    return results
