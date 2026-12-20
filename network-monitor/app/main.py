"""Scheduler + /metrics server. One thread per check family, each with its own
interval, so a hung DNS server can never delay pings. Every check is wrapped so an
exception increments a counter instead of killing the thread."""
import logging
import sys
import threading
import time
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import dns, http as httpcheck, network, system
from .metrics import Registry

log = logging.getLogger("netmon")
HIST_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
COUNTERS = {}


def run_ping(reg, cfg):
    for host in cfg["targets"]:
        r = network.ping(host, cfg.get("count", 3), cfg.get("timeout", 2))
        reg.gauge("network_ping_up", r["up"], "1 if any ping reply received", target=host)
        reg.gauge("network_packet_loss_percent", r["loss_percent"], "ICMP packet loss", target=host)
        reg.gauge("network_ping_latency_ms", r["avg_ms"], "Average ICMP RTT (NaN if no reply)", target=host)


def run_dns(reg, cfg):
    for server in cfg["servers"]:
        for name in cfg["names"]:
            r = dns.resolve(server, name, cfg.get("timeout", 2.0))
            reg.gauge("network_dns_up", r["ok"], "1 if DNS answered with NOERROR + answer", server=server, name=name)
            reg.gauge("network_dns_rcode", r["rcode"], "DNS rcode (-1 = no reply)", server=server, name=name)
            reg.observe("network_dns_resolution_seconds", r["seconds"], "DNS query time", HIST_BUCKETS, server=server)
            if not r["ok"]:
                reg.inc("network_dns_failures_total", 1, "Failed DNS queries", server=server)


def run_http(reg, cfg):
    for url in cfg["urls"]:
        r = httpcheck.check(url, cfg.get("timeout", 5.0))
        reg.gauge("network_http_up", r["up"], "1 if HTTP status 2xx/3xx", url=url)
        reg.gauge("network_http_status", r["status"], "Last HTTP status (0 = no response)", url=url)
        reg.observe("network_http_response_seconds", r["seconds"], "HTTP request time", HIST_BUCKETS, url=url)
        if not r["up"]:
            reg.inc("network_http_failures_total", 1, "Failed HTTP checks", url=url)


def make_system_runner():
    col = system.SystemCollector()

    def run(reg, cfg):
        for k, v in col.collect().items():
            if k.startswith("link_") and k != "link_up":  # cumulative kernel totals
                reg.counter_set("pi_%s_total" % k, v, "usb0 cumulative " + k[5:])
            else:
                reg.gauge("pi_" + k, v, "Pi system metric " + k)
    return run


def loop(name, fn, reg, cfg, stop):
    interval = cfg.get("interval", 30)
    while not stop.is_set():
        t0 = time.monotonic()
        try:
            fn(reg, cfg)
            reg.gauge("netmon_last_run_timestamp_seconds", time.time(), "Last completed run", check=name)
        except Exception:
            log.exception("check %s failed", name)
            reg.inc("netmon_check_errors_total", 1, "Unexpected exceptions in checks", check=name)
        stop.wait(max(0.5, interval - (time.monotonic() - t0)))


def make_handler(reg):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/metrics":
                self.send_error(404)
                return
            body = reg.render().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):  # silence per-request logging (journal is in RAM)
            pass
    return H


def main(path="config/targets.toml"):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    reg = Registry()
    reg.gauge("netmon_start_timestamp_seconds", time.time(), "Agent start time")
    stop = threading.Event()
    runners = {"ping": run_ping, "dns": run_dns, "http": run_http, "system": make_system_runner()}
    for name, fn in runners.items():
        if name in cfg:
            threading.Thread(target=loop, args=(name, fn, reg, cfg[name], stop), daemon=True, name=name).start()
    srv = ThreadingHTTPServer((cfg["server"]["bind"], cfg["server"]["port"]), make_handler(reg))
    log.info("serving /metrics on %s:%s", cfg["server"]["bind"], cfg["server"]["port"])
    try:
        srv.serve_forever()
    finally:
        stop.set()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "config/targets.toml")
