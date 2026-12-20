# network-monitor

A lightweight network-health agent for a **Raspberry Pi Zero (V1.3, no Wi-Fi)** running a
custom **Buildroot** Linux image. It measures ping, DNS, HTTP and Pi health, and exposes
them as Prometheus metrics. A central Prometheus + Grafana + Alertmanager (on your Ubuntu
machine, later EC2) pulls the data.

- Pure Python standard library, Python 3.11+ (needs `tomllib`). No pip packages on the Pi.
- Small: one thread per check family, no heavy imports.
- Failure is data: a dead target reports `up=0`, `loss=100`, latency `NaN`, never a missing metric.

## Architecture

```
 Pi Zero (192.168.7.2)                  Ubuntu (192.168.7.1)                 Internet
 +----------------------+  USB cable   +-------------------------+
 | network-monitor      |==============| NetworkManager "shared" |-- wlan0 --> router / hotspot
 |  ping / dns / http   |  g_ether     |  IP forwarding + NAT    |
 |  system / usb0 stats |  <-> cdc_ether|  dnsmasq (DNS)          |
 |  GET :9100/metrics   |<-- scrape ---|  Prometheus -> Grafana  |
 +----------------------+              |            -> Alertmanager
```

- The Pi's USB port runs in *device* mode (`dwc2` + `g_ether`) and looks like a USB Ethernet
  card. Ubuntu sees it as a normal interface and routes/NATs for it.
- Prometheus **pulls** from the Pi (`192.168.7.2:9100`). The endpoint is bound to the usb0
  address only, never `0.0.0.0`.
- Pinging the gateway (`192.168.7.1`) separately from `1.1.1.1` lets you tell
  "cable/laptop problem" from "internet problem".

## Layout

```
app/        main.py (scheduler + /metrics) network.py dns.py http.py system.py metrics.py
config/     targets.toml            all intervals, targets, bind address
deploy/     deploy.sh               push agent to the Pi over SSH (uses tar, no sftp needed)
            host-setup.sh           Ubuntu: configure the USB link with NAT + DNS
            network-monitor.service systemd unit
server/     Prometheus + Grafana (Docker Compose) and the four dashboards; see server/README.md
tests/      test_agent.py           17 tests, run on your PC (no Pi needed)
```

## Quick start

Full details, including the image build, are in [SETUP.md](SETUP.md).

```sh
python3 -m pytest -q                 # tests, on your PC
sudo deploy/host-setup.sh            # Ubuntu: link + NAT (Pi plugged in, booted)
ssh root@192.168.7.2 'ip route add default via 192.168.7.1'   # until the gateway is in the image
./deploy/deploy.sh                   # push agent + enable the service
curl http://192.168.7.2:9100/metrics
```

## Configuration (`config/targets.toml`)

| Section | Keys | Notes |
|---|---|---|
| `[server]` | `bind`, `port` | Keep `bind` on the Pi's usb0 address. |
| `[ping]` | `interval`, `count`, `timeout`, `targets` | Put the gateway first. |
| `[dns]` | `interval`, `timeout`, `servers`, `names` | Queries each server directly (UDP/53). |
| `[http]` | `interval`, `timeout`, `urls` | Use `http://` unless the image has TLS + CA certs. |
| `[system]` | `interval` | CPU, RAM, temp, uptime, usb0 stats. |

Edit, then run `./deploy/deploy.sh` again. Keep total check work well under each interval.

## Metrics

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `network_ping_up` | gauge | target | 1 if any reply received |
| `network_packet_loss_percent` | gauge | target | ICMP loss over the last burst |
| `network_ping_latency_ms` | gauge | target | average RTT, `NaN` if no reply |
| `network_dns_up` | gauge | server, name | 1 if NOERROR with an answer |
| `network_dns_rcode` | gauge | server, name | DNS rcode, `-1` = no reply |
| `network_dns_resolution_seconds` | histogram | server | query time |
| `network_dns_failures_total` | counter | server | failed queries |
| `network_http_up` / `network_http_status` | gauge | url | 2xx/3xx, last status (0 = no response) |
| `network_http_response_seconds` | histogram | url | request time |
| `network_http_failures_total` | counter | url | failed checks |
| `pi_cpu_usage_percent`, `pi_load1` | gauge | | CPU use, 1-min load |
| `pi_mem_total_bytes`, `pi_mem_available_bytes` | gauge | | RAM |
| `pi_temperature_celsius` | gauge | | SoC temperature |
| `pi_uptime_seconds`, `pi_time_seconds` | gauge | | uptime, Pi clock (compare to detect drift) |
| `pi_link_up` | gauge | | usb0 carrier |
| `pi_link_{rx,tx}_{bytes,errors,dropped}_total` | counter | | usb0 cumulative totals (use `rate()`) |
| `netmon_check_errors_total` | counter | check | unexpected exceptions in a check |
| `netmon_last_run_timestamp_seconds` | gauge | check | last completed run, for staleness alerts |

### Prometheus scrape job

```yaml
scrape_configs:
  - job_name: pi-network-monitor
    scrape_interval: 15s
    static_configs:
      - targets: ["192.168.7.2:9100"]
```

Useful alert expressions: `up{job="pi-network-monitor"} == 0` (agent or link down),
`network_ping_up{target="1.1.1.1"} == 0` (internet), `network_dns_up == 0`,
`pi_temperature_celsius > 70`, `time() - netmon_last_run_timestamp_seconds > 120` (a check hung).

## Security

- Metrics bind only to `192.168.7.2`. Never expose 9100 publicly; use WireGuard for remote access.
- SSH is key-only (Dropbear). Keep private keys and `overlay/etc/dropbear-keys/` out of git.
- The agent runs as root (ping needs it). The attack surface is one read-only text endpoint.

## Known limitations

- Wi-Fi signal metrics don't exist: this board has no Wi-Fi. The usb0 link stats replace them.
- HTTPS checks need Python `ssl` and CA certificates in the image; defaults use plain HTTP.
- No time sync until the Pi has a default route; before that the clock is wrong.

See [SETUP.md](SETUP.md#troubleshooting) for troubleshooting.
