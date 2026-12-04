# Security and privacy

This preview is intended for trusted LANs or VPNs. Do not expose it directly to the Internet. Report vulnerabilities privately to the repository owner; avoid public disclosure of credentials, client IDs, logs or private keys.

## Trust boundaries
The monitor runs as an unprivileged system account. It reads SQLite in read-only mode, parses relay logs, inspects TCP sockets, and sends protocol queries. It does not modify RustDesk configuration. The optional Docker log exporter is a separate root-managed job with Docker daemon access; Docker access is effectively privileged. The monitor itself does not need the socket or docker group.

The SSH collector is a fixed read-only command using a dedicated key and pinned host key. Configure a restricted account with minimum read permissions. The SSH end-to-end integration test is still outstanding.

HTTPS uses TLS 1.2+ and Basic Auth. The password is salted PBKDF2-SHA256 (600,000 iterations). The initial self-signed certificate must be verified before trusting it. Certificate import accepts an unencrypted PEM key, stored in a mode-0600 bundle. Import validates format, key match and leaf dates; chain trust and hostname suitability remain the administrator's responsibility. The health endpoint is unauthenticated within the configured network allowlist.

## Data handling
Client IDs, names, IPs, registration/reachability, relay endpoints, timing and sampled bandwidth are processed locally. LAN discovery can collect self-reported hostname, username, platform and MAC; these responses are unauthenticated. The discovery cache is retained for 24 hours. Statistics default to 90 days (1–365 configurable). The MQTT publisher excludes discovery username and MAC but publishes other inventory and relay metadata as retained messages to the configured broker. Broker passwords are stored in the protected runtime state; TLS for MQTT is optional. Configure a trusted broker with appropriate ACLs and retention. Disabling MQTT does not erase previously retained broker messages.

No telemetry or external analytics are implemented. Network connections are limited to configured sources, local discovery broadcasts, configured MQTT broker, and web clients; package installation can use the configured OS repositories. The monitor does not capture session content. Treat backups, CSV exports and logs as sensitive. Package removal retains runtime data.

## Known limitations
No independent security audit; single admin account; no public Internet hardening, MFA or ACME renewal. SSH remote inputs and parser robustness need further review. HBBR admin access is restricted to local loopback by design. P2P sessions are not visible. Do not interpret absence of evidence as proof of inactivity.
