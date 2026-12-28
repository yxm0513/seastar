"""Prometheus text-format metrics for SeaStar.

Counters/histograms are process-local and deliberately allocation-free on the
hot path; database gauges are sampled only when /metrics is scraped.
"""
from __future__ import annotations

import os
import threading

import psutil

from vms import models, settings
from vms.governance import governance_status
from vms.views._helpers import agent_status

_LOCK = threading.Lock()
_REQUESTS = {}
_LATENCY_SUM = {}
_LATENCY_COUNT = {}


def record_request(method: str, route: str, status: int, duration_s: float) -> None:
    key = (method, route or "unmatched", str(status))
    with _LOCK:
        _REQUESTS[key] = _REQUESTS.get(key, 0) + 1
        _LATENCY_SUM[key] = _LATENCY_SUM.get(key, 0.0) + duration_s
        _LATENCY_COUNT[key] = _LATENCY_COUNT.get(key, 0) + 1


def _label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render() -> str:
    lines = ["# TYPE seastar_http_requests_total counter"]
    with _LOCK:
        requests = dict(_REQUESTS)
        sums = dict(_LATENCY_SUM)
        counts = dict(_LATENCY_COUNT)
    for (method, route, status), count in sorted(requests.items()):
        labels = f'method="{_label(method)}",route="{_label(route)}",status="{status}"'
        lines.append(f"seastar_http_requests_total{{{labels}}} {count}")
        lines.append(f"seastar_http_request_duration_seconds_sum{{{labels}}} {sums[(method, route, status)]:.6f}")
        lines.append(f"seastar_http_request_duration_seconds_count{{{labels}}} {counts[(method, route, status)]}")
    lines.append("# TYPE seastar_http_request_duration_seconds summary")

    proc = psutil.Process(os.getpid())
    lines.append("# TYPE seastar_process_cpu_seconds_total counter")
    lines.append(f"seastar_process_cpu_seconds_total {proc.cpu_times().user + proc.cpu_times().system:.3f}")
    lines.append("# TYPE seastar_process_resident_memory_bytes gauge")
    lines.append(f"seastar_process_resident_memory_bytes {proc.memory_info().rss}")
    lines.append("# TYPE seastar_process_threads gauge")
    lines.append(f"seastar_process_threads {proc.num_threads()}")

    try:
        online, _hb = agent_status()
        lines.append("# TYPE seastar_agent_online gauge")
        lines.append(f"seastar_agent_online {1 if online else 0}")

        flat = settings.get_flat()
        snap, _stale, _age = governance_status(flat=flat)
        if snap:
            metrics = snap.get("metrics") or {}
            for key in ("cpu", "mem", "disk", "bw"):
                val = metrics.get(key)
                if isinstance(val, dict) and val.get("usage_pct") is not None:
                    lines.append("# TYPE seastar_governance_usage_pct gauge")
                    lines.append(f'seastar_governance_usage_pct{{resource="{key}"}} {float(val["usage_pct"]):.2f}')

        lines.append("# TYPE seastar_engine_instances gauge")
        states = {}
        for row in models.EngineInstance.query.all():
            state = row.observed_state or "unknown"
            states[state] = states.get(state, 0) + 1
        for state, count in sorted(states.items()):
            lines.append(f'seastar_engine_instances{{state="{_label(state)}"}} {count}')

        lines.append("# TYPE seastar_rtsp_records gauge")
        lines.append(f"seastar_rtsp_records {models.RTSP.query.count()}")
        lines.append("# TYPE seastar_scan_records gauge")
        scan_states = {}
        for row in models.Scan.query.all():
            state = row.state or "unknown"
            scan_states[state] = scan_states.get(state, 0) + 1
        for state, count in sorted(scan_states.items()):
            lines.append(f'seastar_scan_records{{state="{_label(state)}"}} {count}')
    except Exception:  # pragma: no cover - metrics must never break a scrape
        pass
    return "\n".join(lines) + "\n"
