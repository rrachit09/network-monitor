#!/usr/bin/env python3
"""Generates the four Grafana dashboards into server/grafana/dashboards/*.json.
Edit the panel lists below, run `python3 server/tools/make_dashboards.py`, restart Grafana."""
import json, os

DS = {"type": "prometheus", "uid": "prometheus"}
OUT = os.path.join(os.path.dirname(__file__), "..", "grafana", "dashboards")
J = 'job="pi-network-monitor"'


def target(expr, legend="", ref="A", instant=False):
    t = {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref}
    if instant:
        t.update({"instant": True, "range": False})
    return t


class Dash:
    def __init__(self, uid, title, desc):
        self.d = {"uid": uid, "title": title, "description": desc, "schemaVersion": 39, "version": 1,
                  "editable": True, "tags": ["network-monitor"], "refresh": "15s",
                  "time": {"from": "now-1h", "to": "now"}, "panels": [], "templating": {"list": []}}
        self.x = self.y = 0
        self.rowh = 0
        self.id = 1

    def add(self, p, w, h):
        if self.x + w > 24:
            self.x, self.y, self.rowh = 0, self.y + self.rowh, 0
        p.update({"id": self.id, "gridPos": {"x": self.x, "y": self.y, "w": w, "h": h}, "datasource": DS})
        self.id += 1
        self.x += w
        self.rowh = max(self.rowh, h)
        self.d["panels"].append(p)

    def stat(self, title, expr, w=4, unit="none", mappings=None, thresholds=None, desc=""):
        steps = thresholds or [{"color": "red", "value": None}, {"color": "green", "value": 1}]
        self.add({"type": "stat", "title": title, "description": desc, "targets": [target(expr, instant=True)],
                  "fieldConfig": {"defaults": {"unit": unit, "mappings": mappings or [],
                                               "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []},
                  "options": {"colorMode": "background", "graphMode": "none", "reduceOptions": {"calcs": ["lastNotNull"]}}}, w, 4)

    def ts(self, title, exprs, w=12, unit="none", desc="", minv=None, maxv=None, stack=False):
        t = [target(e, l, chr(65 + i)) for i, (e, l) in enumerate(exprs)]
        custom = {"lineWidth": 1, "fillOpacity": 10, "spanNulls": False, "showPoints": "never"}
        if stack:
            custom["stacking"] = {"mode": "normal"}
        d = {"unit": unit, "custom": custom}
        if minv is not None: d["min"] = minv
        if maxv is not None: d["max"] = maxv
        self.add({"type": "timeseries", "title": title, "description": desc, "targets": t,
                  "fieldConfig": {"defaults": d, "overrides": []},
                  "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}}, w, 8)

    def state(self, title, expr, legend, w=12, desc=""):
        self.add({"type": "state-timeline", "title": title, "description": desc, "targets": [target(expr, legend)],
                  "fieldConfig": {"defaults": {"min": 0, "max": 1, "thresholds": {"mode": "absolute", "steps": [
                      {"color": "red", "value": None}, {"color": "green", "value": 1}]},
                      "mappings": [{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"}, "1": {"text": "UP", "color": "green"}}}],
                      "custom": {"fillOpacity": 80}}, "overrides": []},
                  "options": {"showValue": "never", "mergeValues": True, "legend": {"showLegend": False}}}, w, 8)

    def table(self, title, expr, w=12, desc=""):
        self.add({"type": "table", "title": title, "description": desc, "targets": [dict(target(expr, instant=True), format="table")],
                  "fieldConfig": {"defaults": {}, "overrides": []},
                  "transformations": [{"id": "organize", "options": {"excludeByName": {"Time": True, "job": True, "instance": True, "node": True, "__name__": True}}}]}, w, 8)

    def save(self, fname):
        with open(os.path.join(OUT, fname), "w") as f:
            json.dump(self.d, f, indent=1)


UPDOWN = [{"type": "value", "options": {"0": {"text": "DOWN"}, "1": {"text": "UP"}}}]

# 1 -- availability
d = Dash("nm-availability", "1. Network availability", "Is the path Pi -> Ubuntu -> internet working? Gateway vs internet separates a cable/laptop fault from an ISP fault.")
d.stat("Agent reachable", f'up{{{J}}}', mappings=UPDOWN, desc="Prometheus can scrape the Pi. DOWN = cable, Pi, or agent.")
d.stat("Gateway (192.168.7.1)", f'network_ping_up{{{J},target="192.168.7.1"}}', mappings=UPDOWN, desc="Pi to Ubuntu over USB.")
d.stat("Internet (any of 1.1.1.1, 8.8.8.8)", f'max(network_ping_up{{{J},target=~"1.1.1.1|8.8.8.8"}})', mappings=UPDOWN)
d.stat("DNS (any server)", f'max(network_dns_up{{{J}}})', mappings=UPDOWN)
d.stat("HTTP (any URL)", f'max(network_http_up{{{J}}})', mappings=UPDOWN)
d.stat("Checks stale", f'max(time() - netmon_last_run_timestamp_seconds{{{J}}})', unit="s",
       thresholds=[{"color": "green", "value": None}, {"color": "red", "value": 120}], desc="Seconds since the slowest check last finished. Red = a check hung.")
d.state("Ping reachability by target", f'network_ping_up{{{J}}}', "{{target}}")
d.state("DNS success by server and name", f'network_dns_up{{{J}}}', "{{server}} {{name}}")
d.state("HTTP success by URL", f'network_http_up{{{J}}}', "{{url}}")
d.ts("Availability over selected range (%)", [
    (f'100 * avg_over_time(network_ping_up{{{J}}}[$__range])', "ping {{target}}"),
    (f'100 * avg_over_time(network_dns_up{{{J}}}[$__range])', "dns {{server}} {{name}}"),
    (f'100 * avg_over_time(network_http_up{{{J}}}[$__range])', "http {{url}}")], unit="percent", minv=0, maxv=100,
    desc="Share of samples that were up across the dashboard time range.")
d.save("availability.json")

# 2 -- latency & loss
d = Dash("nm-latency", "2. Latency and packet loss", "ICMP round trip time and loss per target.")
d.ts("Ping latency (avg of burst)", [(f'network_ping_latency_ms{{{J}}}', "{{target}}")], unit="ms", desc="Gaps = no reply (NaN).")
d.ts("Packet loss", [(f'network_packet_loss_percent{{{J}}}', "{{target}}")], unit="percent", minv=0, maxv=100)
d.ts("Latency, 5 min average", [(f'avg_over_time(network_ping_latency_ms{{{J}}}[5m])', "{{target}}")], unit="ms")
d.ts("Loss, 1 hour average", [(f'avg_over_time(network_packet_loss_percent{{{J}}}[1h])', "{{target}}")], unit="percent", minv=0)
d.save("latency.json")

# 3 -- DNS & HTTP
d = Dash("nm-dns-http", "3. DNS and HTTP performance", "Resolver and web response times from histograms; failures from counters.")
d.ts("DNS response time p95", [(f'histogram_quantile(0.95, sum by (le, server) (rate(network_dns_resolution_seconds_bucket{{{J}}}[5m])))', "{{server}}")], unit="s")
d.ts("DNS response time average", [(f'rate(network_dns_resolution_seconds_sum{{{J}}}[5m]) / rate(network_dns_resolution_seconds_count{{{J}}}[5m])', "{{server}}")], unit="s")
d.ts("DNS failures per minute", [(f'60 * rate(network_dns_failures_total{{{J}}}[5m])', "{{server}}")], desc="Counter rate; 0 is healthy.")
d.table("DNS last result (rcode: 0 ok, 3 NXDOMAIN, -1 no reply)", f'network_dns_rcode{{{J}}}')
d.ts("HTTP response time p95", [(f'histogram_quantile(0.95, sum by (le, url) (rate(network_http_response_seconds_bucket{{{J}}}[10m])))', "{{url}}")], unit="s")
d.ts("HTTP failures per hour", [(f'3600 * rate(network_http_failures_total{{{J}}}[15m])', "{{url}}")])
d.table("HTTP last status (0 = no response)", f'network_http_status{{{J}}}')
d.save("dns-http.json")

# 4 -- Pi health
d = Dash("nm-pi-health", "4. Raspberry Pi health", "The monitoring node itself: CPU, memory, temperature, uptime and the USB link.")
d.stat("Temperature", f'pi_temperature_celsius{{{J}}}', unit="celsius",
       thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 60}, {"color": "red", "value": 70}])
d.stat("CPU", f'pi_cpu_usage_percent{{{J}}}', unit="percent",
       thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 70}, {"color": "red", "value": 90}])
d.stat("Memory used", f'100 * (1 - pi_mem_available_bytes{{{J}}} / pi_mem_total_bytes{{{J}}})', unit="percent",
       thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 70}, {"color": "red", "value": 90}])
d.stat("Uptime", f'pi_uptime_seconds{{{J}}}', unit="s", thresholds=[{"color": "blue", "value": None}])
d.stat("USB link", f'pi_link_up{{{J}}}', mappings=UPDOWN)
d.stat("Clock drift", f'pi_time_seconds{{{J}}} - time()', unit="s",
       thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 5}, {"color": "red", "value": 60}], desc="Pi clock minus Prometheus host clock. The Pi has no RTC; large drift = time sync broken.")
d.ts("CPU usage and load", [(f'pi_cpu_usage_percent{{{J}}}', "CPU %"), (f'100 * pi_load1{{{J}}}', "load1 x100")], unit="percent")
d.ts("Memory", [(f'pi_mem_total_bytes{{{J}}} - pi_mem_available_bytes{{{J}}}', "used"), (f'pi_mem_available_bytes{{{J}}}', "available")], unit="bytes", stack=True)
d.ts("Temperature", [(f'pi_temperature_celsius{{{J}}}', "SoC")], unit="celsius")
d.ts("USB link throughput", [(f'rate(pi_link_rx_bytes_total{{{J}}}[1m])', "rx"), (f'rate(pi_link_tx_bytes_total{{{J}}}[1m])', "tx")], unit="Bps")
d.ts("USB link errors and drops (per second)", [
    (f'rate(pi_link_rx_errors_total{{{J}}}[5m])', "rx errors"), (f'rate(pi_link_tx_errors_total{{{J}}}[5m])', "tx errors"),
    (f'rate(pi_link_rx_dropped_total{{{J}}}[5m])', "rx dropped"), (f'rate(pi_link_tx_dropped_total{{{J}}}[5m])', "tx dropped")])
d.ts("Scrape duration", [('scrape_duration_seconds{job="pi-network-monitor"}', "scrape")], unit="s", desc="Slow scrapes can mean the Pi is overloaded.")
d.save("pi-health.json")
print("wrote dashboards")
