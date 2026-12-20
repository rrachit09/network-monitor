"""Minimal Prometheus registry + text exposition format (v0.0.4), stdlib only.

Why hand-written: the image has no prometheus_client, and this keeps RAM low.
Gauge = value that goes up/down. Counter = only increases. Histogram = bucketed
observations (_bucket/_sum/_count) so Prometheus can compute quantiles.
"""
import math
import threading

DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _esc(v):
    return str(v).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _fmt(v):
    if isinstance(v, float):
        if math.isnan(v):
            return "NaN"
        if math.isinf(v):
            return "+Inf" if v > 0 else "-Inf"
    return repr(v) if isinstance(v, float) else str(v)


def _labels(pairs):
    if not pairs:
        return ""
    return "{" + ",".join('%s="%s"' % (k, _esc(v)) for k, v in pairs) + "}"


class Registry:
    def __init__(self):
        self._lock = threading.Lock()
        self._fam = {}  # name -> dict(type, help, samples, buckets)

    def _family(self, name, typ, help_, buckets=None):
        f = self._fam.get(name)
        if f is None:
            f = {"type": typ, "help": help_, "samples": {}, "buckets": buckets}
            self._fam[name] = f
        elif f["type"] != typ:
            raise ValueError("metric %s already registered as %s" % (name, f["type"]))
        return f

    def gauge(self, name, value, help_="", /, **labels):
        with self._lock:
            f = self._family(name, "gauge", help_)
            f["samples"][tuple(sorted(labels.items()))] = float(value)

    def counter_set(self, name, value, help_="", /, **labels):
        """Set a counter to an absolute value read from a source that is itself
        monotonic (e.g. kernel interface statistics)."""
        with self._lock:
            f = self._family(name, "counter", help_)
            f["samples"][tuple(sorted(labels.items()))] = value

    def inc(self, name, amount=1, help_="", /, **labels):
        if amount < 0:
            raise ValueError("counters cannot decrease")
        with self._lock:
            f = self._family(name, "counter", help_)
            key = tuple(sorted(labels.items()))
            f["samples"][key] = f["samples"].get(key, 0) + amount

    def observe(self, name, value, help_="", buckets=DEFAULT_BUCKETS, /, **labels):
        with self._lock:
            f = self._family(name, "histogram", help_, tuple(buckets))
            key = tuple(sorted(labels.items()))
            h = f["samples"].setdefault(key, {"counts": [0] * len(f["buckets"]), "sum": 0.0, "count": 0})
            for i, b in enumerate(f["buckets"]):
                if value <= b:
                    h["counts"][i] += 1  # cumulative applied at render time
                    break
            h["sum"] += value
            h["count"] += 1

    def render(self):
        out = []
        with self._lock:
            for name in sorted(self._fam):
                f = self._fam[name]
                out.append("# HELP %s %s" % (name, f["help"] or name))
                out.append("# TYPE %s %s" % (name, f["type"]))
                for key, val in sorted(f["samples"].items()):
                    if f["type"] == "histogram":
                        cum = 0
                        for b, c in zip(f["buckets"], val["counts"]):
                            cum += c
                            out.append("%s_bucket%s %d" % (name, _labels(key + (("le", _fmt(float(b))),)), cum))
                        out.append("%s_bucket%s %d" % (name, _labels(key + (("le", "+Inf"),)), val["count"]))
                        out.append("%s_sum%s %s" % (name, _labels(key), _fmt(val["sum"])))
                        out.append("%s_count%s %d" % (name, _labels(key), val["count"]))
                    else:
                        out.append("%s%s %s" % (name, _labels(key), _fmt(val)))
        return "\n".join(out) + "\n"
