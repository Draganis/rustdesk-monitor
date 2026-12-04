# HTTPS (0.5.0)
Fresh installations and upgrades from packaged releases use HTTPS on the
existing web port (default 8080). No HTTP listener or cleartext fallback.
On first installation a self-signed RSA-3072 certificate valid for 365 days
is generated with local IP, hostname and localhost SANs. TLS 1.2+ only.
Browser trust is not automatic: verify the SHA256 fingerprint via a trusted
channel before trusting the certificate, or import a trusted CA certificate.
For SSH tunnels use a SAN that matches the actual browser hostname.
The monitor does not issue ACME certificates; renewals are manual or external.

Open https://SERVER:8080/tls after logging in as admin.
Generate a new self-signed certificate for specified DNS/IP SANs, or import
a PEM leaf/chain and matching unencrypted PEM key. Only the public leaf can
be downloaded. Chain trust and hostname suitability are the administrator's
responsibility. A malformed, mismatched, expired or not-yet-valid leaf
is rejected before activation. Valid files are atomically replaced and
new TLS connections pick up the change without restarting the service.
The single bundle is /var/lib/rustdesk-monitor/tls/server.pem (0600).
Never share the bundle or private key.

Recovery/status via trusted Linux shell:
  sudo -u rustdesk-monitor python3 /usr/lib/rustdesk-monitor/tls_manager.py status
  sudo -u rustdesk-monitor python3 /usr/lib/rustdesk-monitor/tls_manager.py generate
  sudo systemctl restart rustdesk-monitor
Custom certs: stage files readable only by the service user, then
  sudo -u rustdesk-monitor python3 /usr/lib/rustdesk-monitor/tls_manager.py import --cert /path/fullchain.pem --key /path/privkey.pem
Remove temporary staging copies securely according to local policy.
Use HTTPS health checks and verify trust in monitoring tools. /health remains
authentication-free within the allowlist. MQTT transport TLS is independent.
Do not expose the service to the public Internet. Existing prototype under
/opt is not yet a supported package upgrade target.
