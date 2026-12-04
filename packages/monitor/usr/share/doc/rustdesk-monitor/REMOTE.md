# Remote and multi-server mode
Install rustdesk-monitor_0.4.0_all.deb on the monitor (Debian 13).
Install rustdesk-monitor-collector_0.4.0_all.deb on the RustDesk host.
The collector package starts no service and makes no SSH changes.

On monitor, create a dedicated SSH key as the service user:
  sudo install -d -m 700 -o rustdesk-monitor -g rustdesk-monitor /var/lib/rustdesk-monitor/ssh
  sudo -u rustdesk-monitor ssh-keygen -t ed25519 -N '' -f /var/lib/rustdesk-monitor/ssh/id_ed25519
On target, use a dedicated unprivileged SSH account. Ensure the account can
read the RustDesk SQLite database (including WAL/SHM) and HBBR log, not
the private key. Use a valid login shell for SSH forced commands.
Install the monitor PUBLIC key into that account's authorized_keys with:
  restrict,command="/usr/bin/rustdesk-monitor-snapshot" ssh-ed25519 PUBLIC_KEY
Do not enable password login or grant sudo for the collector account.
Copy the target host public key from a trusted source into the monitor's
/var/lib/rustdesk-monitor/ssh/known_hosts, in OpenSSH known_hosts format.
For nonstandard SSH ports use [hostname]:port. Verify fingerprint through
an independent trusted channel; never blindly accept ssh-keyscan output.
Set owner rustdesk-monitor and mode 600 on known_hosts and private key.
In the monitor UI open Server / SSH and add a disabled remote source.
Use the per-server directory displayed there instead of ssh in the commands above. Enable the source after setting up the key and known_hosts.
Disable the default local source on a dedicated remote-only monitor. Local LAN discovery runs only if the local source is enabled.
HBBS/HBBR data is collected on the remote host. The remote helper accepts
only a JSON list of up to 512 known IDs and emits a read-only JSON snapshot.
The monitor uses its own aliases, MQTT configuration and admin credentials.
If SSH fails, status becomes unknown rather than offline or zero.
A host running RustDesk in Docker needs a separate adapter (not supported).
To disable a source, use its toggle in the web interface.

Version 0.3.0: multi-server preview, maximum 8 configured sources.
Add a server in the UI with SSH disabled initially, then use its displayed
SSH directory (ssh-<server-id>) instead of ssh in the above instructions.
Install the compatible 0.4.0 collector on each remote host. Each server
has its own pinned known_hosts, dedicated key and alias file.
The existing 0.2.0 remote source is imported as legacy (same ssh directory
and aliases). Existing local installations use the local ID. For a legacy
remote to coexist with a local source, migrate legacy aliases and SSH files
to a new per-server ID first; automated migration is not provided.
Disable sources rather than delete; aliases and SSH files remain on disk.
The monitor can query up to four servers concurrently. A failed source
reports unknown values while other sources continue. MQTT uses per-server
identifiers for newly added remote sources; local/legacy IDs are preserved.
Remote transport end-to-end testing is pending.
