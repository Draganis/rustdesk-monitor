# Architecture and data flow

```mermaid
flowchart TD
  HBBS -->|SQLite read only + OnlineRequest TCP| Collector
  HBBR -->|local usage command, logs, socket list| Collector
  LAN -->|UDP discovery response| Collector
  Collector -->|local or restricted SSH JSON| Monitor
  Monitor -->|HTTPS Basic Auth| Browser
  Monitor -->|optional MQTT retained data| Broker
  Monitor -->|periodic samples| History[(SQLite)]
  Broker --> HA[Home Assistant]
```

## Interfaces
| Interface | Purpose |
| --- | --- |
| TCP 21115 (default) | HBBS native protobuf OnlineRequest, non-loopback source |
| TCP 21117 (default), loopback | HBBR read-only usage command u |
| TCP 21117/21119 | local established socket inspection |
| UDP 21119 | native LAN discovery ping/pong, private subnet |
| SSH TCP 22 (configurable) | optional fixed JSON snapshot command |
| HTTPS TCP 8080 (configurable) | admin UI and API |
| MQTT configurable | optional publication, disabled by default |

Protocol implementation is in server.py and discovery.py. References: RustDesk OSS 1.1.16 peer.rs, rendezvous_server.rs, relay_server.rs in https://github.com/rustdesk/rustdesk-server/tree/1.1.16/src and upstream hbb_common protobuf definitions at https://github.com/rustdesk/hbb_common. No upstream RustDesk binaries are bundled.

Registration is not the same as online reachability; neither implies a remote desktop session. Viewer-only clients can be absent. Discovery may see devices that use a different HBBS. Relay session pairing is inferred from log events and established TCP sockets. A failed data source yields unknown values where supported. Bandwidth is sampled, not total traffic accounting.

The package trees are directly inspectable, including all maintainer scripts and units. Monitor and collector run without root. The optional root log exporter is deliberately separate. Each source has separate aliases and SSH key/host-key directories; MQTT identifiers distinguish newly configured servers. Runtime credentials, certificates, databases and deployment-specific config are never part of the source tree.
