"""Host network address discovery for the network.public_ip setting.

The advertised public IP is only used to build rtsp:// URLs; MediaMTX binds all
interfaces and publishers connect over loopback. Listing local IPv4 addresses
lets operators pick a reachable interface address instead of typing it.
"""
from __future__ import annotations

import logging
import socket

log = logging.getLogger(__name__)

LOOPBACK = "127.0.0.1"


def primary_address():
    """Best-effort local IP used for outbound traffic (no packets are sent)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return ""


def list_addresses():
    """Return (addresses, suggested).

    addresses is an ordered list of {"address", "interface", "primary"} with the
    primary outbound address first and 127.0.0.1 last.
    """
    found = []
    seen = set()
    try:
        import psutil
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            stat = stats.get(name)
            if stat is not None and not stat.isup:
                continue
            for item in addrs:
                if item.family != socket.AF_INET:
                    continue
                ip = item.address or ""
                if not ip or ip == "0.0.0.0" or ip.startswith("127.") or ip in seen:
                    continue
                seen.add(ip)
                found.append({"address": ip, "interface": name, "primary": False})
    except Exception:
        log.exception("failed to enumerate host interface addresses")

    primary = primary_address()
    if primary and primary not in seen:
        found.insert(0, {"address": primary, "interface": "", "primary": True})
    for item in found:
        item["primary"] = item["address"] == primary
    found.sort(key=lambda it: (not it["primary"], it["interface"], it["address"]))
    suggested = primary or (found[0]["address"] if found else LOOPBACK)
    found.append({"address": LOOPBACK, "interface": "loopback", "primary": False})
    return found, suggested


def payload(current):
    addresses, suggested = list_addresses()
    return {
        "current": current or "",
        "suggested": suggested,
        "addresses": addresses,
    }
