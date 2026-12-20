"""DNS check using a hand-built UDP query sent to a *specific* server.

Why not socket.getaddrinfo: it uses the local resolver/cache, so it can't tell you
which server is slow or broken and may answer from cache. A raw query measures
exactly one server's response time and reports its response code (rcode).
"""
import random
import socket
import struct
import time


def build_query(name, qid=None):
    qid = random.randrange(65536) if qid is None else qid
    header = struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0)  # RD=1, one question
    q = b"".join(bytes([len(p)]) + p.encode("ascii") for p in name.rstrip(".").split(".")) + b"\x00"
    return qid, header + q + struct.pack("!HH", 1, 1)  # type A, class IN


def parse_response(data, qid):
    """Return (rcode, answer_count) or raise ValueError."""
    if len(data) < 12:
        raise ValueError("short response")
    rid, flags, _qd, an, _ns, _ar = struct.unpack("!HHHHHH", data[:12])
    if rid != qid:
        raise ValueError("id mismatch")
    return flags & 0xF, an


def resolve(server, name, timeout=2.0, port=53):
    """Return dict(ok, seconds, rcode). ok = NOERROR with at least one answer."""
    qid, pkt = build_query(name)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    t0 = time.monotonic()
    try:
        s.sendto(pkt, (server, port))
        data, _ = s.recvfrom(1024)
        dt = time.monotonic() - t0
        rcode, an = parse_response(data, qid)
        return {"ok": int(rcode == 0 and an > 0), "seconds": dt, "rcode": rcode}
    except (OSError, ValueError):
        return {"ok": 0, "seconds": time.monotonic() - t0, "rcode": -1}  # -1 = no valid reply
    finally:
        s.close()
