#!/usr/bin/env python3
"""Cold vs warm on-demand reader startup latency (ffprobe time-to-stream-info and time-to-ready)."""
import os, time, json, subprocess, urllib.request
BASE="/root/code/.tools/eval"; API="http://127.0.0.1:9997"; URL="rtsp://127.0.0.1:9100/1"
def api(p):
    with urllib.request.urlopen(API+p, timeout=2) as r: return json.load(r)
def get_path(): return api("/v3/paths/get/1")
def pids(needle):
    out=[]
    for pid in os.listdir("/proc"):
        if not pid.isdigit(): continue
        try:
            with open("/proc/%s/cmdline"%pid,"rb") as f: c=f.read().replace(b"\0",b" ").decode(errors="replace")
        except Exception: continue
        if needle in c: out.append(int(pid))
    return out
def ffmpeg_pids():
    out=[]
    for p in pids("eval/test.mp4")+pids("rtsp://127.0.0.1:9100/1"):
        try:
            if open("/proc/%d/comm"%p).read().strip()=="ffmpeg": out.append(p)
        except Exception: pass
    return sorted(set(out))
def wait_idle(timeout=12):
    t0=time.time()
    while time.time()-t0<timeout:
        try: ready=get_path().get("ready", False)
        except Exception: ready=False
        if not ready and not ffmpeg_pids(): return True
        time.sleep(0.15)
    return False
def ffprobe_once():
    t0=time.time()
    p=subprocess.run(["ffprobe","-v","error","-rtsp_transport","tcp","-select_streams","v:0",
        "-show_entries","stream=codec_name,width,height,r_frame_rate","-of","csv=p=0",URL],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    return round(time.time()-t0,3), p.returncode, p.stdout.decode().strip()
def cold_run():
    assert wait_idle(), "not idle"
    t0=time.time()
    p=subprocess.Popen(["ffprobe","-v","error","-rtsp_transport","tcp","-select_streams","v:0",
        "-show_entries","stream=codec_name,width,height,r_frame_rate","-of","csv=p=0",URL],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ready_t=None
    while p.poll() is None:
        if ready_t is None:
            try:
                if get_path().get("ready"): ready_t=round(time.time()-t0,3)
            except Exception: pass
        time.sleep(0.02)
        if time.time()-t0>15: break
    out=p.stdout.read().decode().strip(); rc=p.wait()
    total=round(time.time()-t0,3)
    assert wait_idle(), "not idle after cold run"
    return {"ffprobe_total_s": total, "time_to_path_ready_s": ready_t, "rc": rc, "probe_out": out}

res={"cold": [], "warm": []}
for i in range(3):
    res["cold"].append(cold_run())
    time.sleep(0.3)
# warm: keep a 10s reader active, then probe 3x
r=subprocess.Popen(["ffmpeg","-hide_banner","-loglevel","error","-rtsp_transport","tcp","-i",URL,"-t","10","-c","copy","-f","null","-"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
t0=time.time()
while not get_path().get("ready") and time.time()-t0<10: time.sleep(0.05)
ready_time=round(time.time()-t0,3)
print("warmup via ffmpeg reader -> ready in", ready_time, "s")
for i in range(3):
    el, rc, out = ffprobe_once()
    res["warm"].append({"ffprobe_total_s": el, "rc": rc, "probe_out": out})
    time.sleep(0.3)
r.wait(); assert wait_idle()
res["warm_ready_via_reader_s"]=ready_time
def stats(xs):
    v=sorted(xs); return {"min":v[0],"median":v[len(v)//2],"max":v[-1]}
res["summary"]={"cold_ffprobe_s":stats([x["ffprobe_total_s"] for x in res["cold"]]),
                "cold_time_to_path_ready_s":stats([x["time_to_path_ready_s"] for x in res["cold"]]),
                "warm_ffprobe_s":stats([x["ffprobe_total_s"] for x in res["warm"]])}
with open(BASE+"/results/latency.json","w") as f: json.dump(res,f,indent=2)
print(json.dumps(res,indent=1))
