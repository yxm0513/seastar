#!/bin/bash
# MediaMTX hot-reload test: add/remove paths while readers are active.
set -u
EVAL=/root/code/.tools/eval
cd "$EVAL"
API=http://127.0.0.1:9997
OUT=results/hot_reload.txt
exec > >(tee "$OUT") 2>&1
names(){ curl -sS $API/v3/paths/list | python3 -c 'import json,sys; d=json.load(sys.stdin); print([i["name"] for i in d["items"]])'; }
api_state(){ curl -sS $API/v3/paths/list | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(" ",i["name"],"ready="+str(i["ready"]),"readers="+str(i["readerCount"]),"confName="+str(i["confName"])) for i in d["items"]]'; }
publishers(){ pgrep -x ffmpeg -a | grep 'eval/test.mp4' | sed 's/^/  /' || echo '  (none)'; }

echo "=== T0 reset config v1 (paths 1,2,3) ==="
cp configs/config_v1.yml configs/config.yml; sleep 2
names

echo
echo "=== T1 start long reader on path 1 (12s), 3s after start hot-add path 4 / remove path 2 ==="
ffmpeg -hide_banner -loglevel info -rtsp_transport tcp -i rtsp://127.0.0.1:9100/1 -t 12 -f null - > logs/reader_path1.log 2>&1 &
RP1=$!
sleep 3
echo "reader1 pid $RP1 alive: $(kill -0 $RP1 2>/dev/null && echo yes || echo no)"
echo "state before reload:"; api_state
echo "hot reload -> v2 (paths 1,3,4; path 2 removed, path 4 added)"
cp configs/config_v2.yml configs/config.yml
sleep 2.5
echo "paths after reload: $(names)"
echo "state after reload:"; api_state
echo "reader1 alive after reload: $(kill -0 $RP1 2>/dev/null && echo yes || echo no) (should be yes)"
echo "--- try new path 4 (should auto-start publisher and succeed)"
timeout 12 ffprobe -v error -rtsp_transport tcp -show_entries stream=codec_name,width,height -of csv=p=0 rtsp://127.0.0.1:9100/4; echo "path4 ffprobe rc=$?"
echo "--- try removed path 2 (should fail)"
timeout 8 ffprobe -v error -rtsp_transport tcp -show_entries stream=codec_name -of csv=p=0 rtsp://127.0.0.1:9100/2; echo "path2 ffprobe rc=$? (non-zero = path gone)"
echo "--- reader1 still alive? $(kill -0 $RP1 2>/dev/null && echo yes || echo no)"
echo "--- publishers:"; publishers
echo "--- wait reader1 to finish"; wait $RP1; echo "reader1 exit code=$?"
tail -3 logs/reader_path1.log
sleep 2.5
echo "publishers after idle:"; publishers

echo
echo "=== T2 start long reader on path 3, then hot-remove path 3 while it is reading ==="
ffmpeg -hide_banner -loglevel info -rtsp_transport tcp -i rtsp://127.0.0.1:9100/3 -t 12 -f null - > logs/reader_path3.log 2>&1 &
RP3=$!
sleep 3
echo "reader3 pid $RP3 alive: $(kill -0 $RP3 2>/dev/null && echo yes || echo no)"
echo "state before reload:"; api_state
echo "hot reload -> v3 (paths 1,4; path 3 removed while reader active)"
cp configs/config_v3.yml configs/config.yml
sleep 2.5
echo "paths after reload: $(names)"
echo "state after reload:"; api_state
echo "reader3 alive after removing its path: $(kill -0 $RP3 2>/dev/null && echo yes || echo no)"
for i in 1 2 3 4 5; do sleep 1; echo "  t+$i s reader3 alive: $(kill -0 $RP3 2>/dev/null && echo yes || echo no)"; done
wait $RP3; echo "reader3 exit code=$? (0 = played full 12s, non-zero/early = disconnected)"
tail -4 logs/reader_path3.log
sleep 2.5
echo "publishers after idle:"; publishers

echo
echo "=== T3 restore v4 (paths 1,3,4) and confirm idle ==="
cp configs/config_v4.yml configs/config.yml; sleep 2
echo "paths: $(names)"; api_state; echo "publishers:"; publishers

echo
echo "=== T4 relevant server log lines ==="
grep -nE 'configuration reloaded|reloaded|created|destroyed|removed|runOnDemand|not found|404' logs/mediamtx-server.log | tail -40
