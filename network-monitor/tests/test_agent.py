import math, socket, struct, threading, subprocess, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from app import network, dns, http as httpc, system, metrics, main

BUSYBOX_OK = """PING 1.1.1.1 (1.1.1.1): 56 data bytes
64 bytes from 1.1.1.1: seq=0 ttl=57 time=12.0 ms

--- 1.1.1.1 ping statistics ---
3 packets transmitted, 2 packets received, 33% packet loss
round-trip min/avg/max = 10.000/12.500/15.000 ms
"""
IPUTILS = "3 packets transmitted, 3 received, 0% packet loss, time 2003ms\nrtt min/avg/max/mdev = 1.0/2.0/3.0/0.5 ms\n"


def test_parse_busybox():
    assert network.parse_ping(BUSYBOX_OK) == (3, 2, 12.5)

def test_parse_iputils():
    assert network.parse_ping(IPUTILS) == (3, 3, 2.0)

def fake(out):
    return lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=out, stderr="")

def test_ping_partial_loss():
    r = network.ping("x", runner=fake(BUSYBOX_OK))
    assert round(r["loss_percent"], 1) == 33.3 and r["avg_ms"] == 12.5 and r["up"] == 1

def test_ping_unreachable_is_total_loss():
    r = network.ping("x", runner=fake("ping: sendto: Network is unreachable\n"))
    assert r["loss_percent"] == 100.0 and math.isnan(r["avg_ms"]) and r["up"] == 0

def test_ping_timeout_is_total_loss():
    def boom(*a, **k): raise subprocess.TimeoutExpired("ping", 1)
    assert network.ping("x", runner=boom)["up"] == 0

def _dns_server(rcode, answers):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0))
    def run():
        data, addr = s.recvfrom(512)
        qid = struct.unpack("!H", data[:2])[0]
        s.sendto(struct.pack("!HHHHHH", qid, 0x8180 | rcode, 1, answers, 0, 0) + data[12:], addr)
    threading.Thread(target=run, daemon=True).start()
    return s

def test_dns_ok():
    s = _dns_server(0, 1)
    r = dns.resolve("127.0.0.1", "example.com", 2, s.getsockname()[1])
    assert r["ok"] == 1 and r["rcode"] == 0 and r["seconds"] < 1

def test_dns_nxdomain():
    s = _dns_server(3, 0)
    r = dns.resolve("127.0.0.1", "nope.invalid", 2, s.getsockname()[1])
    assert r["ok"] == 0 and r["rcode"] == 3

def test_dns_timeout():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0))  # never replies
    r = dns.resolve("127.0.0.1", "example.com", 0.2, s.getsockname()[1])
    assert r["ok"] == 0 and r["rcode"] == -1

def test_dns_query_encoding():
    _, pkt = dns.build_query("a.bc", qid=1)
    assert pkt[12:] == b"\x01a\x02bc\x00\x00\x01\x00\x01"

class H(BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(204 if self.path == "/ok" else 500); self.end_headers()
    def log_message(self, *a): pass

def test_http():
    srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    p = srv.server_port
    assert httpc.check("http://127.0.0.1:%d/ok" % p)["up"] == 1
    r = httpc.check("http://127.0.0.1:%d/bad" % p); assert r["status"] == 500 and r["up"] == 0
    srv.shutdown(); assert httpc.check("http://127.0.0.1:1/")["status"] == 0

def test_system_collector(tmp_path):
    def w(p, t):
        f = tmp_path / p.lstrip("/"); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t)
    w("/proc/stat", "cpu 100 0 100 700 100 0 0 0\n"); w("/proc/meminfo", "MemTotal: 400 kB\nMemAvailable: 100 kB\n")
    w("/proc/uptime", "50.5 1\n"); w("/proc/loadavg", "0.5 0 0 1/1 1\n")
    w("/sys/class/thermal/thermal_zone0/temp", "40500\n"); w("/sys/class/net/usb0/carrier", "1\n")
    w("/sys/class/net/usb0/statistics/rx_bytes", "123\n")
    c = system.SystemCollector(root=str(tmp_path)); first = c.collect()
    assert "cpu_usage_percent" not in first and first["mem_available_bytes"] == 102400
    assert first["temperature_celsius"] == 40.5 and first["link_up"] == 1 and first["link_rx_bytes"] == 123
    w("/proc/stat", "cpu 200 0 200 800 100 0 0 0\n")  # +200 busy, +100 idle
    assert round(c.collect()["cpu_usage_percent"], 1) == round(100 * 200 / 300, 1)

def test_exposition_format():
    r = metrics.Registry()
    r.gauge("g", math.nan, "help", target='a"b'); r.inc("c", 2); r.inc("c", 1)
    r.observe("h", 0.03, "", (0.01, 0.05), s="x"); r.observe("h", 0.3, "", (0.01, 0.05), s="x")
    t = r.render()
    assert 'g{target="a\\"b"} NaN' in t and "# TYPE c counter" in t and "\nc 3\n" in t
    assert 'h_bucket{s="x",le="0.05"} 1' in t and 'h_bucket{s="x",le="+Inf"} 2' in t and 'h_count{s="x"} 2' in t

def test_counter_cannot_decrease():
    import pytest
    with pytest.raises(ValueError): metrics.Registry().inc("c", -1)

def test_endpoint_end_to_end():
    reg = metrics.Registry(); reg.gauge("x", 1)
    srv = main.ThreadingHTTPServer(("127.0.0.1", 0), main.make_handler(reg))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    body = urllib.request.urlopen("http://127.0.0.1:%d/metrics" % srv.server_port).read().decode()
    assert "x 1.0" in body

def test_label_named_name_does_not_collide():
    r = metrics.Registry(); r.gauge("m", 1, "h", name="example.com", server="s")
    assert 'm{name="example.com",server="s"} 1.0' in r.render()

def test_run_dns_records_metrics(monkeypatch):
    monkeypatch.setattr(main.dns, "resolve", lambda *a, **k: {"ok": 0, "seconds": 0.1, "rcode": -1})
    r = metrics.Registry(); main.run_dns(r, {"servers": ["s"], "names": ["n"]})
    t = r.render(); assert 'network_dns_up{name="n",server="s"} 0.0' in t and "network_dns_failures_total" in t

def test_system_runner_exports_link_totals_as_counters(tmp_path, monkeypatch):
    monkeypatch.setattr(system.SystemCollector, "collect", lambda self: {"link_rx_bytes": 5, "link_up": 1, "load1": 0.1})
    r = metrics.Registry(); main.make_system_runner()(r, {})
    t = r.render()
    assert "# TYPE pi_link_rx_bytes_total counter" in t and "pi_link_rx_bytes_total 5" in t
    assert "# TYPE pi_link_up gauge" in t
