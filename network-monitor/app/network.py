"""ICMP monitoring by running the system ping (BusyBox or iputils) and parsing it.

Needs no raw-socket code; the ping binary is setuid/root already.
Failure is data: a dead target yields loss=100 and latency=NaN, never a missing metric.
"""
import math
import re
import subprocess

_TX = re.compile(r"(\d+) packets transmitted, (\d+)(?: packets)? received")
_RTT = re.compile(r"min/avg/max(?:/\w+)? = ([\d.]+)/([\d.]+)/([\d.]+)")


def parse_ping(output):
    """Return (sent, received, avg_ms or NaN)."""
    m = _TX.search(output)
    sent, recv = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    r = _RTT.search(output)
    avg = float(r.group(2)) if r else math.nan
    return sent, recv, avg


def ping(host, count=3, timeout=2, runner=subprocess.run):
    """Return dict(loss_percent, avg_ms, up)."""
    cmd = ["ping", "-c", str(count), "-W", str(timeout), host]
    try:
        p = runner(cmd, capture_output=True, text=True, timeout=count * timeout + 3)
        text = (p.stdout or "") + (p.stderr or "")
    except (subprocess.TimeoutExpired, OSError):
        text = ""
    sent, recv, avg = parse_ping(text)
    if sent == 0:  # unreachable / bad address / no summary line: count as total loss
        return {"loss_percent": 100.0, "avg_ms": math.nan, "up": 0}
    loss = (sent - recv) * 100.0 / sent
    return {"loss_percent": loss, "avg_ms": avg if recv else math.nan, "up": 1 if recv else 0}
