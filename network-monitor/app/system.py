"""Pi health + usb0 link stats, read straight from /proc and /sys (no dependencies)."""
import os
import time


def _read(path):
    with open(path) as f:
        return f.read()


def parse_cpu(stat_text):
    parts = stat_text.splitlines()[0].split()[1:]
    vals = [int(x) for x in parts]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)  # idle + iowait
    return sum(vals), idle


def parse_meminfo(text):
    d = {}
    for line in text.splitlines():
        k, v = line.split(":", 1)
        d[k] = int(v.split()[0]) * 1024
    return d["MemTotal"], d["MemAvailable"]


class SystemCollector:
    def __init__(self, root="", iface="usb0"):
        self.root, self.iface = root, iface
        self._prev = None

    def _p(self, p):
        return self.root + p

    def collect(self):
        m = {}
        total, idle = parse_cpu(_read(self._p("/proc/stat")))
        if self._prev and total > self._prev[0]:
            m["cpu_usage_percent"] = 100.0 * (1 - (idle - self._prev[1]) / (total - self._prev[0]))
        self._prev = (total, idle)
        mt, ma = parse_meminfo(_read(self._p("/proc/meminfo")))
        m["mem_total_bytes"], m["mem_available_bytes"] = mt, ma
        m["uptime_seconds"] = float(_read(self._p("/proc/uptime")).split()[0])
        m["load1"] = float(_read(self._p("/proc/loadavg")).split()[0])
        try:
            m["temperature_celsius"] = int(_read(self._p("/sys/class/thermal/thermal_zone0/temp"))) / 1000.0
        except (OSError, ValueError):
            pass
        base = self._p("/sys/class/net/%s" % self.iface)
        try:
            m["link_up"] = 1 if _read(base + "/carrier").strip() == "1" else 0
        except OSError:
            m["link_up"] = 0  # carrier unreadable when interface is down/missing
        for stat in ("rx_bytes", "tx_bytes", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped"):
            try:
                m["link_" + stat] = int(_read(base + "/statistics/" + stat))
            except (OSError, ValueError):
                pass
        m["time_seconds"] = time.time()
        return m
