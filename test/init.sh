rm -rf ../data/ffconf/*
rm -rf ../data/db/*
rm -rf ../data/thumbnail/*
rm -rf /tmp/app*
ps aux  |  grep -i ffserver | grep app  |  awk '{print $2}'  |  xargs kill -9
