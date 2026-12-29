# Security Policy

`ssh-mac-healer` operates strictly on local ARP/neighbor tables and your local OpenSSH client config (`~/.ssh/config`). It never transmits MAC addresses, IP addresses, or SSH configuration outside your machine, and automatically creates a `.bak` backup before writing any change.

To report a vulnerability, please open a GitHub Security Advisory or email `info@tjnovaltd.com`.
