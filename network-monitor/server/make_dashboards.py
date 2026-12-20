"""Generates the four Grafana dashboards (JSON) into grafana/dashboards/.
Edit here, run `python3 make_dashboards.py`, then reload Grafana (or wait ~30 s)."""
import json, os
DS = {"type": "prometheus", "uid": "prometheus"}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grafana", "dashboards")

def target(expr, legend="", ref="A"):
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref}

def panel(pid, title, kind, x, y, w, h, targets, unit=None, desc=None, minv=None, maxv=None, thresholds=None, mappings=None):
    defaults = {"custom": {}}
    if unit: defaults["unit"] = unit
    if minv is not None: defaults["min"] = minv
    if maxv is not None: defaults["max"] = maxv
    if thresholds: defaults["thresholds"] = {"mode": "absolute", "steps": thresholds}
    if mappings: defaults["mappings"] = mappings
    p = {"id": pid, "title": title, "type": kind, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
         "fieldConfig": {"defaults": defaults, "overrides": []}, "options": {}}
    if desc: p["description"] = desc
    if kind == "stat": p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background", "graphMode": "none"}
    if kind == "gauge": p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}}
    return p

def dash(uid, title, panels):
    return {"uid": uid, "title": title, "tags": ["network-monitor"], "timezone": "browser",
            "schemaVersion": 39, "version": 1, "refresh": "15s",
            "time": {"from": "now-1h", "to": "now"}, "panels": panels,
            "templating": {"list": []}, "annotations": {"list": []}}

UPDOWN = [{"color": "red", "value": None}, {"color": "green", "value": 1}]
UPMAP = [{"type": "value", "options": {"0": {"text": "DOWN"}, "1": {"text": "UP"}}}]
GOODBAD = lambda warn, bad: [{"color": "green", "value": None}, {"color": "orange", "value": warn}, {"color": "red", "value": bad}]

dashboards = {
 "availability": dash("nm-availability", "1. Network availability", [
   panel(1, "Pi agent (scrape)", "stat", 0, 0, 4, 4, [target('up{job="pi-network-monitor"}')], thresholds=UPDOWN, mappings=UPMAP, desc="Can Prometheus read the Pi? 0 = cable, power or agent."),
   panel(2, "Gateway 192.168.7.1", "stat", 4, 0, 4, 4, [target('network_ping_up{target="192.168.7.1"}')], thresholds=UPDOWN, mappings=UPMAP, desc="Link between Pi and the laptop."),
   panel(3, "Internet 1.1.1.1", "stat", 8, 0, 4, 4, [target('network_ping_up{target="1.1.1.1"}')], thresholds=UPDOWN, mappings=UPMAP),
   panel(4, "Internet 8.8.8.8", "stat", 12, 0, 4, 4, [target('network_ping_up{target="8.8.8.8"}')], thresholds=UPDOWN, mappings=UPMAP),
   panel(5, "DNS (all lookups ok)", "stat", 16, 0, 4, 4, [target('min(network_dns_up)')], thresholds=UPDOWN, mappings=UPMAP),
   panel(6, "HTTP (all urls ok)", "stat", 20, 0, 4, 4, [target('min(network_http_up)')], thresholds=UPDOWN, mappings=UPMAP),
   panel(7, "Ping up per target", "timeseries", 0, 4, 12, 8, [target("network_ping_up", "{{target}}")], minv=0, maxv=1.1),
   panel(8, "Firing alerts", "timeseries", 12, 4, 12, 8, [target('ALERTS{alertstate="firing"}', "{{alertname}}")], minv=0),
   panel(9, "Availability, last 24h (gateway / internet)", "stat", 0, 12, 12, 4,
         [target('avg_over_time(network_ping_up{target="192.168.7.1"}[24h]) * 100', "gateway", "A"),
          target('avg_over_time(network_ping_up{target="1.1.1.1"}[24h]) * 100', "1.1.1.1", "B")], unit="percent", minv=0, maxv=100,
         thresholds=[{"color": "red", "value": None}, {"color": "orange", "value": 95}, {"color": "green", "value": 99}]),
 ]),
 "latency": dash("nm-latency", "2. Latency and packet loss", [
   panel(1, "Ping latency (avg RTT)", "timeseries", 0, 0, 12, 9, [target("network_ping_latency_ms", "{{target}}")], unit="ms", minv=0, desc="Gaps = no replies (NaN)."),
   panel(2, "Packet loss", "timeseries", 12, 0, 12, 9, [target("network_packet_loss_percent", "{{target}}")], unit="percent", minv=0, maxv=100),
   panel(3, "Latency now", "gauge", 0, 9, 8, 6, [target('network_ping_latency_ms{target="1.1.1.1"}')], unit="ms", minv=0, maxv=300, thresholds=GOODBAD(80, 150)),
   panel(4, "Loss now (1.1.1.1)", "gauge", 8, 9, 8, 6, [target('network_packet_loss_percent{target="1.1.1.1"}')], unit="percent", minv=0, maxv=100, thresholds=GOODBAD(5, 20)),
   panel(5, "Latency jitter (1h stddev)", "timeseries", 16, 9, 8, 6, [target("stddev_over_time(network_ping_latency_ms[1h])", "{{target}}")], unit="ms", minv=0),
 ]),
 "dns-http": dash("nm-dns-http", "3. DNS and HTTP performance", [
   panel(1, "DNS query time p95", "timeseries", 0, 0, 12, 8, [target("histogram_quantile(0.95, sum by (le, server) (rate(network_dns_resolution_seconds_bucket[5m])))", "{{server}}")], unit="s", minv=0),
   panel(2, "DNS result (rcode)", "timeseries", 12, 0, 12, 8, [target("network_dns_rcode", "{{server}} {{name}}")], desc="0 ok, 3 NXDOMAIN, -1 no reply."),
   panel(3, "DNS failures per minute", "timeseries", 0, 8, 12, 8, [target("rate(network_dns_failures_total[5m]) * 60", "{{server}}")], minv=0),
   panel(4, "HTTP response time p95", "timeseries", 12, 8, 12, 8, [target("histogram_quantile(0.95, sum by (le, url) (rate(network_http_response_seconds_bucket[10m])))", "{{url}}")], unit="s", minv=0),
   panel(5, "HTTP status", "stat", 0, 16, 12, 5, [target("network_http_status", "{{url}}")], thresholds=[{"color": "red", "value": None}, {"color": "green", "value": 200}, {"color": "red", "value": 400}]),
   panel(6, "HTTP failures per hour", "timeseries", 12, 16, 12, 5, [target("increase(network_http_failures_total[1h])", "{{url}}")], minv=0),
 ]),
 "pi-health": dash("nm-pi-health", "4. Raspberry Pi system health", [
   panel(1, "CPU usage", "gauge", 0, 0, 6, 6, [target("pi_cpu_usage_percent")], unit="percent", minv=0, maxv=100, thresholds=GOODBAD(60, 85)),
   panel(2, "Temperature", "gauge", 6, 0, 6, 6, [target("pi_temperature_celsius")], unit="celsius", minv=20, maxv=90, thresholds=GOODBAD(60, 70)),
   panel(3, "Memory used", "gauge", 12, 0, 6, 6, [target("(1 - pi_mem_available_bytes / pi_mem_total_bytes) * 100")], unit="percent", minv=0, maxv=100, thresholds=GOODBAD(70, 90)),
   panel(4, "Uptime", "stat", 18, 0, 6, 6, [target("pi_uptime_seconds")], unit="s", thresholds=[{"color": "green", "value": None}]),
   panel(5, "CPU and load", "timeseries", 0, 6, 12, 8, [target("pi_cpu_usage_percent", "cpu %", "A"), target("pi_load1 * 100", "load1 x100", "B")], minv=0),
   panel(6, "Temperature history", "timeseries", 12, 6, 12, 8, [target("pi_temperature_celsius", "SoC")], unit="celsius"),
   panel(7, "usb0 traffic", "timeseries", 0, 14, 12, 8, [target("rate(pi_link_rx_bytes[2m])", "rx", "A"), target("rate(pi_link_tx_bytes[2m])", "tx", "B")], unit="Bps", minv=0),
   panel(8, "usb0 errors and drops (per sec)", "timeseries", 12, 14, 12, 8, [target("rate(pi_link_rx_errors[5m]) + rate(pi_link_tx_errors[5m])", "errors", "A"), target("rate(pi_link_rx_dropped[5m]) + rate(pi_link_tx_dropped[5m])", "drops", "B")], minv=0),
   panel(9, "Pi clock offset vs Prometheus", "timeseries", 0, 22, 12, 6, [target("pi_time_seconds - time()", "offset")], unit="s", desc="Near 0 when NTP works."),
   panel(10, "Agent check errors", "timeseries", 12, 22, 12, 6, [target("increase(netmon_check_errors_total[1h])", "{{check}}")], minv=0),
 ]),
}
os.makedirs(OUT, exist_ok=True)
for name, d in dashboards.items():
    with open(os.path.join(OUT, name + ".json"), "w") as f:
        json.dump(d, f, indent=1)
    print("wrote", name, len(d["panels"]), "panels")
