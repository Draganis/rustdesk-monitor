# Test status — development preview

Previously exercised on Debian 13 LXC with RustDesk OSS 1.1.16: native package installation, live HBBS queries, local LAN discovery, MQTT publishing to an isolated Mosquitto broker, TLS 1.2/1.3, rejection of plaintext and TLS 1.1, certificate import/key mismatch handling and live reload, history sampling and synthetic duration calculations, duplicate session handling, CSV escaping, package upgrade and prototype migration/rollback. Docker host and bridge HBBS collection were exercised with official 1.1.16 images; root-managed log export was tested directly. Multi-source failure isolation and duplicate IDs were tested with mocked remote snapshots.

Not yet verified end-to-end: restricted SSH transport, active relay bandwidth/session capture in Docker, full authenticated browser flows, actual HA discovery after migration, long-running/load tests, Ubuntu and non-amd64 runtime compatibility, independent security audit. These are release blockers for a stable 1.0.

CI initially checks Python syntax, shell syntax and package construction only. It is not a security certification or substitute for integration tests.
