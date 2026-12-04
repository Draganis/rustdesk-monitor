# Persistent statistics 0.6.0
A separate unprivileged systemd timer samples sources every 60 seconds
after the last run completes. It operates independently of browser or MQTT.
Database: /var/lib/rustdesk-monitor/history.sqlite3 (SQLite WAL, mode 0600).
Retention defaults to 90 days, configurable as history_retention_days
(1..365) in /etc/rustdesk-monitor/config.json. Deletion occurs per sample;
SQLite reuses freed pages, file size need not shrink automatically.
No pre-installation uptime reconstruction. Closed sessions still present
in HBBR log tails can be imported and are deduplicated by server, UUID
and start time. Missing/rotated logs may cause permanent gaps.
Client reachability duration is estimated only between matching adjacent
known samples at most 150s apart; transitions and gaps remain unknown.
Availability percentage uses observed known time; coverage is relative
to the entire requested window. Neither metric is remote desktop time.
Bandwidth: sum of current HBBR usage kbit/s values, only if parsed rows
match the confirmed paired relay count; missing/unsupported data is NULL.
Not a byte counter, no extrapolated traffic totals. Chart averages are
sample-weighted, not time-weighted; peaks are sampled, not true maxima.
Authenticated /statistics and /api/statistics (server/window query).
CSV via /api/statistics.csv?server=local&window=24h&kind=clients
(kind clients, sessions, buckets; window 1h,24h,7d,30d).
Sessions are selected by completion time and limited to 10000 per export.
Client metadata includes ID and display name, relay endpoints contain IPs.
Keep database/backups private. P2P sessions not visible.
For consistent backup while running use SQLite online backup API or stop
the timer and monitoring service before copying database and WAL files.
