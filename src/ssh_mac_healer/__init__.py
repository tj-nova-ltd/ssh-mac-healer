"""Zero-dependency cross-platform LAN SSH config healer by MAC address."""

from .healer import HostTarget, HealResult, parse_arp_output, update_ssh_config_text, heal_targets

__version__ = "0.1.0"
__all__ = [
    "HostTarget",
    "HealResult",
    "parse_arp_output",
    "update_ssh_config_text",
    "heal_targets",
    "__version__",
]
