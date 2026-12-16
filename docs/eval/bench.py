#!/usr/bin/env python3
"""Rough MediaMTX fan-out benchmark: 1/5/20 RTSP readers of one on-demand 720p path.
Samples /proc CPU/RSS and MediaMTX Control API; writes results/bench.json."""
import os, sys, time, json, subprocess, urllib.request, statistics

BASE = "/root/code/.tools/eval"
API = "http://127.0.0.1:9997"
URL = "rtsp://127.0.0.1:9100/1"
CLK = os.sysconf("SC_CLK_TCK")
DURATION = 12
NS = [1, 5, 20]

def api(path):
    with urllib.request.urlopen(API + path, timeout=2) as r:
        return json.load(r)

def get_path():
    return api("/v3/paths/get/1")

def proc_pids(needle):
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace")
        except Exception:
            continue
        if needle in cmd:
            out.append(int(pid))
    return out

def cpu_ticks(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            s = f.read()
        rest = s.rsplit(")", 1)[1].split()
        return int(rest[11]) + int(rest[12])
    except Exception:
        return None

def rss_kb(pid):
    try:
        with open("/proc/%d/status" % pid) as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except Exception:
        pass
    return None

def publishers():
    return [p for p in proc_pids("eval/test.mp4") if "ffmpeg" in open("/proc/%d/comm" % p).read()]

def rtsp_readers():
    out = []
    for p in proc_pids("rtsp://127.0.0.1:9100/1"):
        try:
            if open("/proc/%d/comm" % p).read().strip() != "ffmpeg":
                continue
            with open("/proc/%d/cmdline" % p, "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace")
            if "eval/test.mp4" in cmd:
                continue
            out.append(p)
        except Exception:
            pass
    return out

def mediamtx_pid():
    for p in proc_pids("/root/code/.tools/mediamtx"):
        try:
            if open("/proc/%d/comm" % p).read().strip() == "mediamtx":
                return p
        except Exception:
            pass
    raise RuntimeError("mediamtx process not found")

def wait_idle(timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            ready = get_path().get("ready", False)
        except Exception:
            ready = False
        if not ready and not publishers() and not rtsp_readers():
            return True
        time.sleep(0.2)
    return False

def spawn_reader():
    return subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-rtsp_transport", "tcp",
         "-i", URL, "-t", str(DURATION), "-c", "copy", "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def snap(pid):
    return (time.time(), cpu_ticks(pid), rss_kb(pid))

def summarize(pid, samples):
    valid = [s for s in samples if s[1] is not None]
    if len(valid) < 2:
        return None
    dt = valid[-1][0] - valid[0][0]
    dticks = valid[-1][1] - valid[0][1]
    rss = [s[2] for s in valid if s[2] is not None]
    return {"pid": pid, "cpu_pct_of_one_core": round(dticks / CLK / dt * 100, 2),
            "cpu_seconds": round(dticks / CLK, 2),
            "rss_max_mb": round(max(rss) / 1024.0, 1) if rss else None,
            "rss_avg_mb": round(statistics.mean(rss) / 1024.0, 1) if rss else None,
            "samples": len(valid), "window_s": round(dt, 2)}

def main():
    host = {"nproc": os.cpu_count()}
    try:
        host["loadavg_start"] = os.getloadavg()
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    host["cpu_model"] = line.split(":", 1)[1].strip()
                    break
    except Exception:
        pass
    out = {"host": host, "duration_param_s": DURATION, "runs": []}
    mtx_pid = mediamtx_pid()
    # baseline before any reader
    assert wait_idle(), "not idle before baseline"
    base = {"rss_mb": round((rss_kb(mtx_pid) or 0) / 1024.0, 1)}
    out["mediate_baseline"] = base
    print("host:", host, "mediattx_pid:", mtx_pid, "baseline_rss_mb:", base["rss_mb"])

    for n in NS:
        assert wait_idle(), "not idle before N=%d" % n
        time.sleep(0.2)
        reader_procs = [spawn_reader() for _ in range(n)]
        t_launch = time.time()
        mtx_pub_samples = {}
        mtx_meta_samples = []
        mtx_samples = []
        pubs_seen = {}
        readers_seen = {}
        api_samples = []
        readers_done_wall = None
        while True:
            now = time.time()
            # /proc snapshots
            mtx_samples.append(snap(mtx_pid))
            for p in publishers():
                pubs_seen.setdefault(p, []).append(snap(p))
            for p in rtsp_readers():
                readers_seen.setdefault(p, []).append(snap(p))
            # API snapshot
            try:
                t = get_path()
                api_samples.append({"t": round(now - t_launch, 3), "ready": t.get("ready"),
                                    "readerCount": t.get("readerCount"),
                                    "bytesSent": t.get("bytesSent"),
                                    "bytesReceived": t.get("bytesReceived")})
            except Exception as e:
                api_samples.append({"t": round(now - t_launch, 3), "error": str(e)})
            alive = [p for p in reader_procs if p.poll() is None]
            if not alive:
                readers_done_wall = time.time()
                break
            time.sleep(0.25)
        # idle shutdown timing
        t_idle0 = time.time()
        idle_ok = wait_idle(12)
        idle_delay = time.time() - t_idle0
        rcs = [p.returncode for p in reader_procs]
        wall = [round(readers_done_wall - t_launch, 2)] if readers_done_wall else []

        # CPU / RSS summaries
        mtx_sum = summarize(mtx_pid, mtx_samples)
        pub_sums = [summarize(p, s) for p, s in pubs_seen.items()]
        reader_sums = [summarize(p, s) for p, s in readers_seen.items()]
        reader_cpu_total = round(sum(x["cpu_pct_of_one_core"] for x in reader_sums if x), 2)

        # throughput over samples where all readers are present and stream ready
        steady = [x for x in api_samples if x.get("readerCount") == n and x.get("bytesSent") is not None]
        if len(steady) < 3:
            steady = [x for x in api_samples if x.get("readerCount", 0) and x.get("bytesSent") is not None]
        thr = None
        if len(steady) >= 2:
            # drop first and last third to avoid ramp; use middle samples
            k = max(1, len(steady) // 4)
            w = steady[k:len(steady) - k] if len(steady) - 2 * k >= 2 else steady
            dt = w[-1]["t"] - w[0]["t"]
            if dt > 0:
                total_bps = (w[-1]["bytesSent"] - w[0]["bytesSent"]) * 8.0 / dt
                in_bps = (w[-1]["bytesReceived"] - w[0]["bytesReceived"]) * 8.0 / dt
                thr = {"window_s": round(dt, 2), "samples": len(w),
                       "readers_seen": sorted(set(x["readerCount"] for x in w)),
                       "total_mbit_s": round(total_bps / 1e6, 2),
                       "per_reader_mbit_s": round(total_bps / n / 1e6, 2),
                       "publisher_ingress_mbit_s": round(in_bps / 1e6, 2),
                       "path_bytesSent_total_mb": round(w[-1]["bytesSent"] / 1048576.0, 2)}
        run = {
            "readers": n,
            "reader_exit_codes": rcs,
            "reader_processes_seen": len(readers_seen),
            "publisher_processes_seen": len(pubs_seen),
            "reader_wall_s": wall[0] if wall else None,
            "mediate_cpu_pct_of_one_core": mtx_sum["cpu_pct_of_one_core"] if mtx_sum else None,
            "mediate_cpu_seconds": mtx_sum["cpu_seconds"] if mtx_sum else None,
            "mediate_rss_max_mb": mtx_sum["rss_max_mb"] if mtx_sum else None,
            "mediate_rss_avg_mb": mtx_sum["rss_avg_mb"] if mtx_sum else None,
            "publishers": pub_sums,
            "publisher_cpu_pct_of_one_core": round(sum(x["cpu_pct_of_one_core"] for x in pub_sums if x), 2),
            "publisher_rss_max_mb": max([x["rss_max_mb"] for x in pub_sums if x and x["rss_max_mb"]] or [0]),
            "reader_cpu_pct_total": reader_cpu_total,
            "throughput": thr,
            "api_samples_count": len(api_samples),
            "max_readerCount_api": max([x.get("readerCount", 0) for x in api_samples] or [0]),
            "idle_shutdown_ok": idle_ok,
            "idle_shutdown_after_last_reader_s": round(idle_delay, 2),
        }
        out["runs"].append(run)
        print(json.dumps({k: run[k] for k in ("readers", "reader_exit_codes", "reader_processes_seen",
              "publisher_processes_seen", "reader_wall_s", "mediate_cpu_pct_of_one_core",
              "mediate_cpu_seconds", "mediate_rss_max_mb", "mediate_rss_avg_mb",
              "publisher_cpu_pct_of_one_core", "publisher_rss_max_mb", "reader_cpu_pct_total",
              "throughput", "max_readerCount_api", "idle_shutdown_ok",
              "idle_shutdown_after_last_reader_s")}, indent=1))
        # ensure all reader processes reaped
        for p in reader_procs:
            try: p.wait(timeout=2)
            except Exception: pass
    with open(os.path.join(BASE, "results/bench.json"), "w") as f:
        json.dump(out, f, indent=2)
    print("wrote", os.path.join(BASE, "results/bench.json"))

if __name__ == "__main__":
    main()
