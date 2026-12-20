"""HTTP availability check. Plain http:// works out of the box; https:// needs
Python ssl + CA certificates in the image (check before relying on it)."""
import http.client
import time
from urllib.parse import urlparse


def check(url, timeout=5.0):
    """Return dict(status, seconds, up). status=0 means no HTTP response at all."""
    u = urlparse(url)
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    t0 = time.monotonic()
    try:
        c = cls(u.hostname, u.port, timeout=timeout)
        c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers={"User-Agent": "pi-netmon/1"})
        r = c.getresponse()
        r.read(1024)
        status = r.status
        c.close()
        return {"status": status, "seconds": time.monotonic() - t0, "up": int(200 <= status < 400)}
    except (OSError, http.client.HTTPException):
        return {"status": 0, "seconds": time.monotonic() - t0, "up": 0}
